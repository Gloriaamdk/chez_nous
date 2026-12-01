import io
from datetime import date, datetime

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from chez_nous.depenses_excel import EXEMPLE_DATE, EXEMPLE_MONTANT, EXEMPLE_NOTE
from chez_nous.models import Depense, Logement, Paiement, Reservation

from .tests import APIAuthentifiee


def classeur_vers_fichier(classeur, nom="depenses.xlsx"):
    tampon = io.BytesIO()
    classeur.save(tampon)
    return SimpleUploadedFile(
        nom,
        tampon.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def csv_fichier(texte, nom="depenses.csv"):
    return SimpleUploadedFile(nom, texte.encode("utf-8-sig"), content_type="text/csv")


class DepensesExcelTests(APIAuthentifiee):
    def setUp(self):
        super().setUp()
        self.studio = Logement.objects.create(
            nom="Studio Lomé",
            type=Logement.Type.STUDIO,
            pays="TG",
            ville="Lomé",
        )
        self.salon = Logement.objects.create(
            nom="Chambre-salon",
            type=Logement.Type.CHAMBRE_SALON,
            pays="TG",
            ville="Lomé",
        )

    def apercu(self, fichier):
        return self.client.post("/api/depenses/apercu/", {"fichier": fichier}, format="multipart")

    def confirmer(self, apercu, doublons=False):
        lignes = []
        for ligne in apercu["lignes"]:
            if not ligne["valide"]:
                continue
            if ligne["doublon"] and not doublons:
                continue
            lignes.append(
                {
                    "numero": ligne["numero"],
                    "date": ligne["date"],
                    "logement": ligne["logement"],
                    "categorie": ligne["categorie"],
                    "montant": ligne["montant"],
                    "note": ligne["note"],
                    "accepter_doublon": bool(ligne["doublon"] and doublons),
                }
            )
        return self.client.post("/api/depenses/importer/", {"lignes": lignes}, format="json")

    def test_le_modele_contient_le_mode_d_emploi_et_les_listes(self):
        reponse = self.client.get("/api/depenses/modele/")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("spreadsheetml", reponse["Content-Type"])
        self.assertIn("modele-depenses.xlsx", reponse["Content-Disposition"])

        classeur = load_workbook(io.BytesIO(reponse.content))
        self.assertEqual(classeur.sheetnames[0], "Dépenses")
        self.assertIn("Mode d'emploi", classeur.sheetnames)
        self.assertEqual(classeur["Listes"].sheet_state, "hidden")

        feuille = classeur["Dépenses"]
        self.assertEqual([cellule.value for cellule in feuille[1]], [
            "Date",
            "Logement",
            "Catégorie",
            "Montant (FCFA)",
            "Note",
        ])
        self.assertEqual(feuille["A2"].number_format, "DD/MM/YYYY")
        valeur_date = feuille["A2"].value
        if isinstance(valeur_date, datetime):
            valeur_date = valeur_date.date()
        self.assertEqual(valeur_date, EXEMPLE_DATE)
        self.assertEqual(feuille["B2"].value, "Chambre-salon")
        self.assertEqual(feuille["C2"].value, "Ménage")
        self.assertEqual(feuille["D2"].value, EXEMPLE_MONTANT)
        self.assertEqual(feuille["E2"].value, EXEMPLE_NOTE)

        formules = " ".join(
            str(validation.formula1) for validation in feuille.data_validations.dataValidation
        )
        self.assertIn("Listes!$A$2:$A$3", formules)
        self.assertIn("Listes!$B$2:$B$9", formules)
        noms = [cellule.value for cellule in classeur["Listes"]["A"] if cellule.value]
        self.assertEqual(noms, ["Logements", "Chambre-salon", "Studio Lomé"])
        categories = [cellule.value for cellule in classeur["Listes"]["B"] if cellule.value]
        self.assertIn("Électricité/Eau", categories)
        self.assertIn("Commission Airbnb", categories)

        notice = " ".join(
            str(cellule.value) for cellule in classeur["Mode d'emploi"]["A"] if cellule.value
        )
        self.assertIn("jj/mm/aaaa", notice)
        self.assertIn("doublon", notice)

    def test_import_xlsx_tolere_les_variations_et_signale_les_erreurs(self):
        classeur = Workbook()
        feuille = classeur.active
        feuille.title = "Dépenses"
        feuille.append(["Date", "Logement", "Catégorie", "Montant (FCFA)", "Note"])
        feuille.append([datetime(2026, 12, 3), "studio lome", "Électricité/Eau", 25000, "Facture"])
        feuille.append(["04/12/2026", "STUDIO LOMÉ", "menage", "25 000", "Courses"])
        feuille.append(["05/12/2026", "chambre-salon", "Commission Airbnb", "25000 FCFA", "Décembre"])
        feuille.append(["32/13/2026", "Studio Lomé", "Ménage", 1000, "Mauvaise date"])
        feuille.append(["06/12/2026", "Villa", "Ménage", 1000, "Logement inconnu"])
        feuille.append(["06/12/2026", "Studio Lomé", "Ménage", "abc", "Mauvais montant"])
        feuille.append(["06/12/2026", "Studio Lomé", "Loyer", 1000, "Mauvaise catégorie"])
        feuille.append([None, "Studio Lomé", "Ménage", 1000, "Date vide"])

        avant = Depense.objects.count()
        reponse = self.apercu(classeur_vers_fichier(classeur))
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(Depense.objects.count(), avant)
        self.assertEqual(reponse.data["resume"]["valides"], 3)
        self.assertEqual(reponse.data["resume"]["erreurs"], 5)

        par_note = {ligne["note"]: ligne for ligne in reponse.data["lignes"]}
        self.assertEqual(par_note["Facture"]["date"], "2026-12-03")
        self.assertEqual(par_note["Facture"]["logement"], str(self.studio.id))
        self.assertEqual(par_note["Facture"]["categorie"], "electricite_eau")
        self.assertEqual(par_note["Facture"]["montant"], 25000)
        self.assertTrue(par_note["Facture"]["selectionnee"])
        self.assertEqual(par_note["Courses"]["montant"], 25000)
        self.assertEqual(par_note["Courses"]["categorie"], "menage")
        self.assertEqual(par_note["Décembre"]["categorie"], "commission_airbnb")
        self.assertEqual(par_note["Décembre"]["logement_nom"], "Chambre-salon")

        self.assertIn("Ligne 5", par_note["Mauvaise date"]["erreurs"][0])
        self.assertIn("n’est pas valide", par_note["Mauvaise date"]["erreurs"][0])
        self.assertIn("Ligne 6", par_note["Logement inconnu"]["erreurs"][0])
        self.assertIn("inconnu", par_note["Logement inconnu"]["erreurs"][0])
        self.assertIn("Ligne 7", par_note["Mauvais montant"]["erreurs"][0])
        self.assertIn("Ligne 8", par_note["Mauvaise catégorie"]["erreurs"][0])
        self.assertIn("Ligne 9", par_note["Date vide"]["erreurs"][0])
        self.assertFalse(par_note["Logement inconnu"]["selectionnee"])

        confirmation = self.confirmer(reponse.data)
        self.assertEqual(confirmation.status_code, 200, confirmation.data)
        self.assertEqual(confirmation.data["importees"], 3)
        self.assertEqual(Depense.objects.count(), 3)
        facture = Depense.objects.get(libelle="Facture")
        self.assertEqual(facture.logement, self.studio)
        self.assertEqual(facture.categorie, Depense.Categorie.ELECTRICITE_EAU)
        self.assertEqual(facture.montant, 25000)

    def test_import_csv_virgule_point_virgule_et_bom(self):
        virgules = (
            "Date,Logement,Catégorie,Montant (FCFA),Note\n"
            "07/12/2026,studio lome,Fournitures,\"25\u202f000\",Balai\n"
        )
        point_virgules = (
            "sep=;\n"
            "Date;Logement;Catégorie;Montant (FCFA);Note\n"
            "08/12/2026;Chambre-salon;Internet;15000 FCFA;Box\n"
        )
        premier = self.apercu(csv_fichier(virgules))
        self.assertEqual(premier.status_code, 200, premier.data)
        self.assertEqual(premier.data["lignes"][0]["numero"], 2)
        self.assertEqual(premier.data["lignes"][0]["montant"], 25000)
        self.assertEqual(premier.data["lignes"][0]["categorie"], "fournitures")
        self.assertEqual(self.confirmer(premier.data).status_code, 200)

        second = self.apercu(csv_fichier(point_virgules, "autre.csv"))
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data["lignes"][0]["numero"], 3)
        self.assertEqual(second.data["lignes"][0]["logement_nom"], "Chambre-salon")
        self.assertEqual(second.data["lignes"][0]["categorie"], "internet")
        self.assertEqual(self.confirmer(second.data).data["importees"], 1)
        self.assertEqual(Depense.objects.count(), 2)

    def test_les_doublons_ne_sont_pas_reimportes_sans_confirmation(self):
        Depense.objects.create(
            logement=self.studio,
            categorie=Depense.Categorie.MENAGE,
            libelle="Serpillière",
            montant=5000,
            date=date(2026, 12, 2),
        )
        texte = (
            "Date;Logement;Catégorie;Montant;Note\n"
            "02/12/2026;Studio Lomé;Ménage;5000;Serpillière\n"
            "02/12/2026;Studio Lomé;Ménage;5000;Serpillière\n"
            "02/12/2026;Studio Lomé;Ménage;5000;Autre note\n"
        )
        apercu = self.apercu(csv_fichier(texte))
        self.assertEqual(apercu.status_code, 200, apercu.data)
        self.assertEqual(apercu.data["resume"]["doublons"], 2)
        self.assertEqual(apercu.data["resume"]["valides"], 3)
        for ligne in apercu.data["lignes"][:2]:
            self.assertTrue(ligne["doublon"])
            self.assertFalse(ligne["selectionnee"])
            self.assertIn("doublon probable", ligne["avertissement"])
        self.assertFalse(apercu.data["lignes"][2]["doublon"])

        sans = self.confirmer(apercu.data, doublons=False)
        self.assertEqual(sans.status_code, 200, sans.data)
        self.assertEqual(sans.data["importees"], 1)
        self.assertEqual(Depense.objects.count(), 2)

        avec = self.confirmer(apercu.data, doublons=True)
        self.assertEqual(avec.status_code, 200, avec.data)
        self.assertEqual(avec.data["importees"], 2)
        self.assertEqual(Depense.objects.filter(libelle="Serpillière").count(), 3)

    def test_une_ligne_invalide_annule_tout_l_import(self):
        reponse = self.client.post(
            "/api/depenses/importer/",
            {
                "lignes": [
                    {
                        "numero": 2,
                        "date": "2026-12-09",
                        "logement": str(self.studio.id),
                        "categorie": "taxes",
                        "montant": 4000,
                        "note": "Taxe",
                    },
                    {
                        "numero": 3,
                        "date": "2026-12-09",
                        "logement": "00000000-0000-0000-0000-000000000000",
                        "categorie": "taxes",
                        "montant": 4000,
                        "note": "Introuvable",
                    },
                ]
            },
            format="json",
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Ligne 3", reponse.data["detail"])
        self.assertEqual(Depense.objects.count(), 0)

    def test_une_note_vide_prend_la_categorie_comme_libelle(self):
        texte = "Date,Logement,Catégorie,Montant (FCFA),Note\n09/12/2026,Studio Lomé,Taxes,3000,\n"
        apercu = self.apercu(csv_fichier(texte))
        self.assertTrue(apercu.data["lignes"][0]["valide"])
        self.assertEqual(self.confirmer(apercu.data).data["importees"], 1)
        self.assertEqual(Depense.objects.get().libelle, "Taxes")

    def test_export_filtre_la_periode_et_le_logement_avec_la_synthese(self):
        sejour = Reservation.objects.create(
            logement=self.studio,
            client_nom="Awa",
            client_telephone="90000000",
            canal="whatsapp",
            mode="nuitee",
            date_arrivee=date(2026, 12, 10),
            date_depart=date(2026, 12, 12),
            montant_prevu=40000,
        )
        sejour.generer_echeances()
        Paiement.objects.create(
            reservation=sejour,
            montant=40000,
            date=date(2026, 12, 11),
            nature="acompte",
        )
        Paiement.objects.create(
            reservation=sejour,
            montant=9000,
            date=date(2026, 11, 5),
            nature="acompte",
        )
        Depense.objects.create(
            logement=self.studio,
            categorie=Depense.Categorie.ENTRETIEN,
            libelle="=2+2",
            montant=8000,
            date=date(2026, 12, 12),
        )
        Depense.objects.create(
            logement=self.salon,
            libelle="Peinture",
            montant=2000,
            date=date(2026, 12, 2),
        )
        Depense.objects.create(
            logement=self.studio,
            libelle="Ancienne",
            montant=1500,
            date=date(2026, 11, 2),
        )

        reponse = self.client.get(
            "/api/depenses/export/",
            {"debut": "2026-12-01", "fin": "2026-12-31", "logement": str(self.studio.id)},
        )
        self.assertEqual(reponse.status_code, 200)
        classeur = load_workbook(io.BytesIO(reponse.content))
        self.assertEqual(classeur.sheetnames[0], "Synthèse")
        depenses = classeur["Dépenses"]
        notes = [depenses.cell(ligne, 5).value for ligne in range(2, depenses.max_row + 1)]
        self.assertIn("=2+2", notes)
        self.assertNotIn("Peinture", notes)
        self.assertNotIn("Ancienne", notes)
        self.assertEqual(depenses.cell(2, 5).data_type, "s")

        synthese = classeur["Synthèse"]
        self.assertEqual(synthese["A1"].value, "Synthèse")
        self.assertIn("01/12/2026", synthese["A2"].value)
        self.assertIn("Studio Lomé", synthese["A3"].value)
        self.assertEqual(synthese["B6"].value, 40000)
        self.assertEqual(synthese["C6"].value, 8000)
        self.assertEqual(synthese["D6"].value, 32000)
        textes = " ".join(str(cellule.value) for row in synthese.iter_rows() for cellule in row if cellule.value)
        self.assertIn("Par logement", textes)
        self.assertIn("Par mois", textes)
        self.assertIn("décembre 2026", textes)
        self.assertNotIn("novembre 2026", textes)

    def test_la_synthese_calcule_le_benefice_par_logement_et_par_mois(self):
        sejour = Reservation.objects.create(
            logement=self.studio,
            client_nom="Awa",
            client_telephone="90000000",
            canal="whatsapp",
            mode="nuitee",
            date_arrivee=date(2026, 12, 10),
            date_depart=date(2026, 12, 12),
            montant_prevu=40000,
        )
        sejour.generer_echeances()
        Paiement.objects.create(
            reservation=sejour,
            montant=15000,
            date=date(2026, 12, 11),
            nature="acompte",
        )
        annule = Reservation.objects.create(
            logement=self.salon,
            client_nom="Koffi",
            client_telephone="90000001",
            canal="telephone",
            mode="nuitee",
            date_arrivee=date(2026, 11, 2),
            date_depart=date(2026, 11, 4),
            montant_prevu=20000,
            annulee=True,
        )
        annule.generer_echeances()
        Paiement.objects.create(
            reservation=annule,
            montant=20000,
            date=date(2026, 11, 3),
            nature="acompte",
        )
        Depense.objects.create(
            logement=self.studio,
            libelle="Eau",
            montant=8000,
            date=date(2026, 12, 12),
        )
        Depense.objects.create(
            logement=self.salon,
            libelle="Peinture",
            montant=2000,
            date=date(2026, 11, 2),
        )

        reponse = self.client.get("/api/synthese/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["montant_encaisse"], 15000)
        self.assertEqual(reponse.data["depenses"], 10000)
        self.assertEqual(reponse.data["revenus"], 15000)
        self.assertEqual(reponse.data["benefice_net"], 5000)
        self.assertEqual(reponse.data["montant_encaisse_annule"], 20000)

        par_nom = {ligne["nom"]: ligne for ligne in reponse.data["par_logement"]}
        self.assertEqual(par_nom["Studio Lomé"]["revenus"], 15000)
        self.assertEqual(par_nom["Studio Lomé"]["depenses"], 8000)
        self.assertEqual(par_nom["Studio Lomé"]["benefice"], 7000)
        self.assertEqual(par_nom["Chambre-salon"]["revenus"], 0)
        self.assertEqual(par_nom["Chambre-salon"]["depenses"], 2000)
        self.assertEqual(par_nom["Chambre-salon"]["benefice"], -2000)

        self.assertEqual(
            [(ligne["libelle"], ligne["benefice"]) for ligne in reponse.data["par_mois"]],
            [("décembre 2026", 7000), ("novembre 2026", -2000)],
        )

        tableau = self.client.get("/api/tableau-de-bord/")
        self.assertEqual(tableau.data["benefice_net"], 5000)
        self.assertEqual(tableau.data["depenses"], 10000)

    def test_modifier_ou_supprimer_une_depense_met_a_jour_la_synthese(self):
        creation = self.client.post(
            "/api/depenses/",
            {
                "logement": str(self.studio.id),
                "libelle": "Eau",
                "montant": 8000,
                "date": "2026-12-03",
            },
            format="json",
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        self.assertEqual(creation.data["categorie"], "autre")
        identifiant = creation.data["id"]

        modification = self.client.patch(
            f"/api/depenses/{identifiant}/",
            {"montant": 3000, "categorie": "electricite_eau", "libelle": "Eau et courant"},
            format="json",
        )
        self.assertEqual(modification.status_code, 200, modification.data)
        self.assertEqual(modification.data["categorie_libelle"], "Électricité/Eau")
        self.assertEqual(self.client.get("/api/synthese/").data["depenses"], 3000)
        self.assertEqual(self.client.get("/api/synthese/").data["benefice_net"], -3000)

        suppression = self.client.delete(f"/api/depenses/{identifiant}/")
        self.assertEqual(suppression.status_code, 204)
        self.assertEqual(self.client.get("/api/synthese/").data["depenses"], 0)
        self.assertEqual(Depense.objects.count(), 0)

    def test_les_fichiers_sont_refuses_sans_connexion(self):
        client = APIClient()
        self.assertEqual(client.get("/api/depenses/modele/").status_code, 401)
        self.assertEqual(client.get("/api/depenses/export/").status_code, 401)
        self.assertEqual(client.post("/api/depenses/apercu/", {}, format="multipart").status_code, 401)
        self.assertEqual(client.post("/api/depenses/importer/", {"lignes": []}, format="json").status_code, 401)

    def test_un_fichier_inadapte_est_refuse(self):
        vide = self.apercu(csv_fichier("Date,Logement,Catégorie,Montant,Note\n"))
        self.assertEqual(vide.status_code, 400)
        self.assertIn("aucune dépense", vide.data["detail"])

        mauvais = self.apercu(SimpleUploadedFile("notes.txt", b"bonjour", content_type="text/plain"))
        self.assertEqual(mauvais.status_code, 400)
        self.assertIn(".xlsx", mauvais.data["detail"])

        ancien = self.apercu(SimpleUploadedFile("ancien.xls", b"pas un classeur", content_type="application/vnd.ms-excel"))
        self.assertEqual(ancien.status_code, 400)
        self.assertIn(".xls", ancien.data["detail"])
