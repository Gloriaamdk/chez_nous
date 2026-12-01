"""Modèle, lecture et export Excel des dépenses.

Le fichier sert à la propriétaire, souvent depuis son téléphone : les messages
d’erreur citent le numéro de ligne, et l’import confirmé est une seule
transaction.
"""

import csv
import io
import re
import unicodedata
import uuid
from datetime import date, datetime
from zipfile import BadZipFile

from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from .finances import bilan, depenses_filtrees
from .models import Depense, Logement

TYPE_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TAILLE_MAX = 2 * 1024 * 1024
LIGNES_MAX = 2000
LIGNES_SAISIE = 1000

COLONNES = ("Date", "Logement", "Catégorie", "Montant (FCFA)", "Note")
EXEMPLE_DATE = date(2026, 12, 1)
EXEMPLE_MONTANT = 25000
EXEMPLE_NOTE = "Exemple — à remplacer"

PIN = "1F3D33"
CREME = "F8F0E4"
CARAMEL = "C08A55"
CARAMEL_DOUX = "F6EBDD"
ENCRE = "1F3D33"
LIGNE = "EADFD2"

_DEVISE = re.compile(r"(?i)\b(fcfa|xof|cfa|francs?)\b")
_CARTES_ENTETES = {
    "date": "date",
    "logement": "logement",
    "categorie": "categorie",
    "montant": "montant",
    "montant fcfa": "montant",
    "montant en fcfa": "montant",
    "note": "note",
    "notes": "note",
    "libelle": "note",
    "commentaire": "note",
}
_OBLIGATOIRES = ("date", "logement", "categorie", "montant")


class ErreurImport(Exception):
    """Message déjà rédigé pour l’écran."""


def normaliser(valeur):
    if valeur is None:
        return ""
    texte = str(valeur).strip().casefold()
    texte = unicodedata.normalize("NFD", texte)
    texte = "".join(caractere for caractere in texte if unicodedata.category(caractere) != "Mn")
    return " ".join(texte.split())


def normaliser_entete(valeur):
    texte = normaliser(valeur).replace("(", " ").replace(")", " ").replace("/", " ")
    return " ".join(texte.split())


def _index_categories():
    index = {}
    for valeur, libelle in Depense.Categorie.choices:
        index[normaliser(libelle)] = valeur
        index[normaliser(valeur)] = valeur
        index[normaliser(valeur).replace("_", " ")] = valeur
        sans_barre = " ".join(normaliser(libelle).replace("/", " ").split())
        index[sans_barre] = valeur
    index.update(
        {
            "eau": Depense.Categorie.ELECTRICITE_EAU,
            "electricite": Depense.Categorie.ELECTRICITE_EAU,
            "reparation": Depense.Categorie.ENTRETIEN,
            "reparations": Depense.Categorie.ENTRETIEN,
            "entretien reparations": Depense.Categorie.ENTRETIEN,
            "commission": Depense.Categorie.COMMISSION_AIRBNB,
            "taxe": Depense.Categorie.TAXES,
        }
    )
    return index


def parser_date(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        try:
            converti = from_excel(valeur)
        except (ValueError, OverflowError, TypeError):
            return None
        jour = converti.date() if isinstance(converti, datetime) else converti
        if jour.year < 2000 or jour.year > 2100:
            return None
        return jour
    if valeur is None:
        return None
    texte = str(valeur).strip()
    if not texte:
        return None
    if " " in texte:
        texte = texte.split(" ", 1)[0]
    for forme in (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d/%m/%y",
        "%d-%m-%y",
        "%d.%m.%y",
    ):
        try:
            jour = datetime.strptime(texte, forme).date()
        except ValueError:
            continue
        if 2000 <= jour.year <= 2100:
            return jour
    return None


def parser_montant(valeur):
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, int):
        return valeur if 0 < valeur <= 2_000_000_000 else None
    if isinstance(valeur, float):
        if valeur <= 0 or abs(valeur - round(valeur)) > 1e-6:
            return None
        nombre = int(round(valeur))
        return nombre if nombre <= 2_000_000_000 else None
    if valeur is None:
        return None
    texte = str(valeur).strip()
    if not texte:
        return None
    for espace in ("\u00a0", "\u202f", "\u2009", "\u2007"):
        texte = texte.replace(espace, " ")
    texte = _DEVISE.sub("", texte)
    compact = "".join(texte.split())
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", compact):
        compact = compact.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+", compact):
        compact = compact.replace(",", "")
    elif re.fullmatch(r"\d+,[0-9]{1,2}", compact):
        entier, decimales = compact.split(",")
        if int(decimales) != 0:
            return None
        compact = entier
    elif re.fullmatch(r"\d+\.[0-9]{1,2}", compact):
        entier, decimales = compact.split(".")
        if int(decimales) != 0:
            return None
        compact = entier
    if not re.fullmatch(r"\d+", compact):
        return None
    nombre = int(compact)
    if nombre <= 0 or nombre > 2_000_000_000:
        return None
    return nombre


def _affichage(valeur):
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        return valeur.strftime("%d/%m/%Y")
    if isinstance(valeur, date):
        return valeur.strftime("%d/%m/%Y")
    return " ".join(str(valeur).split())


def _message(numero, texte):
    return f"Ligne {numero} : {texte}"


def _cle(jour, logement_id, montant, note):
    return (jour.isoformat(), str(logement_id), int(montant), normaliser(note))


def _cles_enregistrees():
    return {
        _cle(depense.date, depense.logement_id, depense.montant, depense.libelle)
        for depense in Depense.objects.all().only("date", "logement_id", "montant", "libelle")
    }


def _libelle_note(note, categorie):
    texte = " ".join(str(note or "").split())
    if texte:
        return texte
    return dict(Depense.Categorie.choices)[categorie]


def _lire_csv(contenu):
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ErreurImport("Le fichier CSV doit être enregistré en UTF-8.") from exc
    if not texte.strip():
        raise ErreurImport("Le fichier ne contient aucune dépense.")
    lignes = texte.splitlines()
    premiere = lignes[0].strip()
    if premiere.lower().startswith("sep=") and len(premiere) <= 6:
        delimiteur = premiere[4:5] or ";"
        texte = "\n".join(lignes[1:])
    else:
        delimiteur = ";" if premiere.count(";") > premiere.count(",") else ","
    lecteur = csv.reader(io.StringIO(texte), delimiter=delimiteur)
    brutes = []
    for numero, valeurs in enumerate(lecteur, start=1):
        if premiere.lower().startswith("sep=") and len(premiere) <= 6:
            numero += 1
        if any(cellule.strip() for cellule in valeurs):
            brutes.append((numero, valeurs))
    return brutes


def _lire_xlsx(contenu):
    try:
        classeur = load_workbook(io.BytesIO(contenu), data_only=False, read_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise ErreurImport(
            "Ce fichier Excel est illisible. Enregistrez-le de nouveau au format .xlsx."
        ) from exc
    try:
        if "Dépenses" in classeur.sheetnames:
            feuille = classeur["Dépenses"]
        else:
            feuille = classeur.active
        brutes = []
        for numero, row in enumerate(feuille.iter_rows(values_only=True), start=1):
            valeurs = list(row)
            if any(valeur is not None and str(valeur).strip() for valeur in valeurs):
                brutes.append((numero, valeurs))
        return brutes
    finally:
        classeur.close()


def _colonnes(brutes):
    for indice, (numero, valeurs) in enumerate(brutes[:8]):
        colonnes = {}
        for position, valeur in enumerate(valeurs):
            cle = _CARTES_ENTETES.get(normaliser_entete(valeur))
            if cle and cle not in colonnes:
                colonnes[cle] = position
        if set(_OBLIGATOIRES) <= set(colonnes):
            return colonnes, brutes[indice + 1 :]
        if colonnes:
            break
    raise ErreurImport(
        "La première ligne doit contenir les colonnes Date, Logement, Catégorie, Montant et Note."
    )


def _cellule(valeurs, colonnes, nom):
    position = colonnes.get(nom)
    if position is None or position >= len(valeurs):
        return None
    return valeurs[position]


def analyser_fichier(nom, contenu):
    suffixe = ""
    if nom and "." in nom:
        suffixe = "." + nom.rsplit(".", 1)[-1].lower()
    if suffixe == ".xls":
        raise ErreurImport(
            "Enregistrez le fichier au format .xlsx. L’ancien format .xls n’est pas accepté."
        )
    if suffixe not in {".xlsx", ".csv"}:
        raise ErreurImport("Choisissez un fichier Excel (.xlsx) ou CSV (.csv).")
    if contenu is None or len(contenu) == 0:
        raise ErreurImport("Le fichier est vide.")
    if len(contenu) > TAILLE_MAX:
        raise ErreurImport("Le fichier est trop lourd (2 Mo au plus).")
    brutes = _lire_csv(contenu) if suffixe == ".csv" else _lire_xlsx(contenu)
    if not brutes:
        raise ErreurImport("Le fichier ne contient aucune dépense.")
    colonnes, donnees = _colonnes(brutes)
    if not donnees:
        raise ErreurImport("Le fichier ne contient aucune dépense.")
    if len(donnees) > LIGNES_MAX:
        raise ErreurImport(f"Le fichier dépasse {LIGNES_MAX} lignes.")
    return _apercu(colonnes, donnees)


def _apercu(colonnes, donnees):
    logements = list(Logement.objects.all())
    par_nom = {}
    for logement in logements:
        par_nom.setdefault(normaliser(logement.nom), []).append(logement)
    categories = _index_categories()
    cles = _cles_enregistrees()
    vues = set()
    lignes = []
    for numero, valeurs in donnees:
        brut = {
            "date": _cellule(valeurs, colonnes, "date"),
            "logement": _cellule(valeurs, colonnes, "logement"),
            "categorie": _cellule(valeurs, colonnes, "categorie"),
            "montant": _cellule(valeurs, colonnes, "montant"),
            "note": _cellule(valeurs, colonnes, "note"),
        }
        if all(
            brut[nom] is None or str(brut[nom]).strip() == ""
            for nom in ("date", "logement", "categorie", "montant", "note")
        ):
            continue
        lignes.append(_ligne_apercu(numero, brut, par_nom, categories, cles, vues))
    if not lignes:
        raise ErreurImport("Le fichier ne contient aucune dépense.")
    valides = sum(1 for ligne in lignes if ligne["valide"])
    return {
        "lignes": lignes,
        "resume": {
            "total": len(lignes),
            "valides": valides,
            "erreurs": len(lignes) - valides,
            "doublons": sum(1 for ligne in lignes if ligne["doublon"]),
        },
    }


def _ligne_apercu(numero, brut, par_nom, categories, cles, vues):
    erreurs = []
    jour = parser_date(brut["date"])
    if brut["date"] is None or str(brut["date"]).strip() == "":
        erreurs.append(_message(numero, "la date est manquante."))
    elif jour is None:
        erreurs.append(
            _message(
                numero,
                f"la date « {_affichage(brut['date'])} » n’est pas valide. Utilisez le format jj/mm/aaaa.",
            )
        )

    nom = _affichage(brut["logement"])
    logement = None
    if not nom:
        erreurs.append(_message(numero, "le logement est manquant."))
    else:
        correspondances = par_nom.get(normaliser(nom), [])
        if len(correspondances) == 1:
            logement = correspondances[0]
        elif len(correspondances) > 1:
            erreurs.append(
                _message(numero, f"plusieurs logements correspondent à « {nom} ».")
            )
        else:
            erreurs.append(_message(numero, f"le logement « {nom} » est inconnu."))

    categorie = None
    libelle_categorie = _affichage(brut["categorie"])
    if not libelle_categorie:
        erreurs.append(_message(numero, "la catégorie est manquante."))
    else:
        categorie = categories.get(normaliser(libelle_categorie))
        if categorie is None:
            categorie = categories.get(" ".join(normaliser(libelle_categorie).replace("/", " ").split()))
        if categorie is None:
            choix = ", ".join(libelle for _valeur, libelle in Depense.Categorie.choices)
            erreurs.append(
                _message(
                    numero,
                    f"la catégorie « {libelle_categorie} » est inconnue. Choisissez parmi : {choix}.",
                )
            )

    montant = parser_montant(brut["montant"])
    if brut["montant"] is None or str(brut["montant"]).strip() == "":
        erreurs.append(_message(numero, "le montant est manquant."))
    elif montant is None:
        erreurs.append(
            _message(
                numero,
                f"le montant « {_affichage(brut['montant'])} » n’est pas valide. Indiquez un nombre entier en FCFA.",
            )
        )

    note = _affichage(brut["note"])
    if len(note) > 160:
        erreurs.append(_message(numero, "la note dépasse 160 caractères."))

    valide = not erreurs
    doublon = False
    avertissement = ""
    if valide:
        libelle = _libelle_note(note, categorie)
        cle = _cle(jour, logement.id, montant, libelle)
        if cle in cles or cle in vues:
            doublon = True
            avertissement = _message(
                numero,
                "doublon probable, même date, même logement, même montant et même note. "
                "Il ne sera pas réimporté, sauf si vous le cochez.",
            )
        vues.add(cle)

    return {
        "numero": numero,
        "valide": valide,
        "doublon": doublon,
        "selectionnee": valide and not doublon,
        "date": jour.isoformat() if jour else None,
        "logement": str(logement.id) if logement else "",
        "logement_nom": logement.nom if logement else nom,
        "categorie": categorie or "",
        "categorie_libelle": dict(Depense.Categorie.choices).get(categorie, libelle_categorie),
        "montant": montant,
        "note": note,
        "erreurs": erreurs,
        "avertissement": avertissement,
    }


def importer_lignes(lignes):
    """Enregistre les lignes confirmées. Tout est annulé si une ligne est invalide."""
    if not isinstance(lignes, list) or not lignes:
        raise ErreurImport("Aucune ligne à importer.")
    if len(lignes) > LIGNES_MAX:
        raise ErreurImport(f"L’import dépasse {LIGNES_MAX} lignes.")

    with transaction.atomic():
        par_id = {str(logement.id): logement for logement in Logement.objects.all()}
        par_nom = {}
        for logement in par_id.values():
            par_nom.setdefault(normaliser(logement.nom), []).append(logement)
        categories = _index_categories()
        cles = _cles_enregistrees()
        objets = []
        ignorees = 0
        for brute in lignes:
            if not isinstance(brute, dict):
                raise ErreurImport("Une ligne confirmée est illisible.")
            numero = brute.get("numero") or "?"
            preparer = _preparer_confirmation(numero, brute, par_id, par_nom, categories)
            cle = preparer["cle"]
            if cle in cles and brute.get("accepter_doublon") is not True:
                ignorees += 1
                continue
            objets.append(preparer["objet"])
            cles.add(cle)
        if not objets:
            raise ErreurImport(
                "Aucune ligne à importer. Les doublons ne sont pas repris, sauf si vous les cochez."
            )
        Depense.objects.bulk_create(objets)
        return len(objets), ignorees


def _preparer_confirmation(numero, brute, par_id, par_nom, categories):
    jour = parser_date(brute.get("date"))
    if jour is None:
        raise ErreurImport(_message(numero, "la date n’est plus valide."))

    logement = par_id.get(str(brute.get("logement") or ""))
    if logement is None and brute.get("logement_nom"):
        correspondances = par_nom.get(normaliser(brute.get("logement_nom")), [])
        if len(correspondances) == 1:
            logement = correspondances[0]
    if logement is None:
        raise ErreurImport(_message(numero, "le logement n’existe plus."))

    categorie = categories.get(normaliser(brute.get("categorie")))
    if categorie is None:
        raise ErreurImport(_message(numero, "la catégorie n’est plus valide."))

    montant = parser_montant(brute.get("montant"))
    if montant is None:
        raise ErreurImport(_message(numero, "le montant n’est plus valide."))

    note = _affichage(brute.get("note"))
    if len(note) > 160:
        raise ErreurImport(_message(numero, "la note dépasse 160 caractères."))
    libelle = _libelle_note(note, categorie)
    return {
        "cle": _cle(jour, logement.id, montant, libelle),
        "objet": Depense(
            id=uuid.uuid4(),
            logement=logement,
            categorie=categorie,
            libelle=libelle,
            montant=montant,
            date=jour,
        ),
    }


def _remplir(cellule, valeur):
    if isinstance(valeur, str) and valeur[:1] in ("=", "+", "-", "@"):
        cellule.value = valeur
        cellule.data_type = "s"
    else:
        cellule.value = valeur
    return cellule


def _style_entete(feuille, derniere=None):
    remplissage = PatternFill("solid", fgColor=PIN)
    police = Font(bold=True, color=CREME, name="Calibri", size=12)
    for cellule in feuille[1]:
        cellule.fill = remplissage
        cellule.font = police
        cellule.alignment = Alignment(vertical="center", horizontal="left")
    feuille.row_dimensions[1].height = 22
    fin = derniere or max(feuille.max_row, 1)
    feuille.auto_filter.ref = f"A1:E{fin}"
    feuille.freeze_panes = "A2"
    feuille.page_setup.orientation = "landscape"
    feuille.page_setup.fitToPage = True
    feuille.page_setup.fitToWidth = 1
    feuille.page_setup.fitToHeight = 0
    feuille.sheet_properties.tabColor = PIN
    feuille.oddHeader.left.text = "Chez Nous"
    largeurs = (16, 28, 26, 20, 42)
    for indice, largeur in enumerate(largeurs, start=1):
        feuille.column_dimensions[get_column_letter(indice)].width = largeur


def _bordure():
    trait = Side(style="thin", color=LIGNE)
    return Border(left=trait, right=trait, top=trait, bottom=trait)


def modele_xlsx():
    logements = list(Logement.objects.all())
    classeur = Workbook()
    depenses = classeur.active
    depenses.title = "Dépenses"
    depenses.append(COLONNES)
    nom_exemple = logements[0].nom if logements else "Votre logement"
    depenses.append([EXEMPLE_DATE, None, "Ménage", EXEMPLE_MONTANT, EXEMPLE_NOTE])
    _remplir(depenses.cell(2, 2), nom_exemple)
    depenses["A2"].number_format = "DD/MM/YYYY"
    depenses["D2"].number_format = "#,##0"
    for cellule in depenses[2]:
        cellule.fill = PatternFill("solid", fgColor=CARAMEL_DOUX)
        cellule.font = Font(name="Calibri", size=11, color=ENCRE, italic=True)
    for ligne in range(2, LIGNES_SAISIE + 2):
        depenses.cell(ligne, 1).number_format = "DD/MM/YYYY"
        depenses.cell(ligne, 4).number_format = "#,##0"
    _style_entete(depenses)

    listes = classeur.create_sheet("Listes")
    listes["A1"] = "Logements"
    listes["B1"] = "Catégories"
    for indice, logement in enumerate(logements, start=2):
        _remplir(listes.cell(indice, 1), logement.nom)
    for indice, (_valeur, libelle) in enumerate(Depense.Categorie.choices, start=2):
        listes.cell(indice, 2, libelle)
    listes.sheet_state = "hidden"

    if logements:
        validation_logement = DataValidation(
            type="list",
            formula1=f"=Listes!$A$2:$A${len(logements) + 1}",
            allow_blank=True,
            showErrorMessage=True,
            showInputMessage=True,
            errorTitle="Logement",
            error="Choisissez un logement de la liste.",
            promptTitle="Logement",
            prompt="Ce sont les logements déjà enregistrés dans Chez Nous.",
        )
        validation_logement.add(f"B2:B{LIGNES_SAISIE + 1}")
        depenses.add_data_validation(validation_logement)
    fin_categories = len(Depense.Categorie.choices) + 1
    validation_categorie = DataValidation(
        type="list",
        formula1=f"=Listes!$B$2:$B${fin_categories}",
        allow_blank=True,
        showErrorMessage=True,
        showInputMessage=True,
        errorTitle="Catégorie",
        error="Choisissez une catégorie de la liste.",
        promptTitle="Catégorie",
        prompt="Ménage, entretien, électricité, internet, fournitures, commission, taxes ou autre.",
    )
    validation_categorie.add(f"C2:C{LIGNES_SAISIE + 1}")
    depenses.add_data_validation(validation_categorie)

    notice = classeur.create_sheet("Mode d'emploi", 1)
    notice.sheet_properties.tabColor = CARAMEL
    paragraphes = _notice(bool(logements))
    notice["A1"] = "Importer des dépenses dans Chez Nous"
    notice["A1"].font = Font(bold=True, name="Calibri", size=16, color=PIN)
    for indice, paragraphe in enumerate(paragraphes, start=3):
        notice.cell(indice, 1, paragraphe)
        notice.cell(indice, 1).alignment = Alignment(wrap_text=True, vertical="top")
        notice.row_dimensions[indice].height = 36
    notice.column_dimensions["A"].width = 108
    notice.page_setup.fitToPage = True
    notice.page_setup.fitToWidth = 1
    notice.page_setup.fitToHeight = 1
    notice.oddHeader.left.text = "Chez Nous"

    classeur.properties.title = "Dépenses — Chez Nous"
    classeur.properties.creator = "Chez Nous"
    classeur.active = depenses
    tampon = io.BytesIO()
    classeur.save(tampon)
    return tampon.getvalue()


def _notice(avec_logements):
    lignes = [
        "1. Remplissez la feuille « Dépenses ». Une ligne correspond à une dépense.",
        "2. Date : format jj/mm/aaaa, par exemple 01/12/2026. Une date reconnue par Excel convient aussi.",
        "3. Logement : choisissez dans la liste déroulante. Ce sont vos logements, tels qu’ils sont nommés dans l’application.",
        "4. Catégorie : choisissez dans la liste (Ménage, Entretien/Réparations, Électricité/Eau, Internet, Fournitures, Commission Airbnb, Taxes, Autre).",
        "5. Montant : un nombre entier, en FCFA. Vous pouvez écrire 25000, 25 000 ou 25000 FCFA.",
        "6. Note : ce que vous voulez retrouver (facture, course, nom du prestataire). Si vous la laissez vide, la catégorie sert de libellé.",
        "7. La ligne d’exemple, sur fond caramel, est à modifier ou à supprimer. Si vous l’importez telle quelle, elle sera enregistrée.",
        "8. Enregistrez au format Excel (.xlsx). Un CSV en UTF-8, séparé par des points-virgules ou des virgules, convient aussi.",
        "9. Dans l’application : Argent, puis « Importer depuis Excel ». Vérifiez l’aperçu, puis confirmez. Seules les lignes valides cochées sont enregistrées.",
        "10. Un doublon probable (même date, même logement, même montant, même note) n’est pas réimporté, sauf si vous le cochez.",
    ]
    if not avec_logements:
        lignes.insert(
            2,
            "Aucun logement n’est enregistré pour le moment. Ajoutez-les dans l’application, puis téléchargez de nouveau ce modèle.",
        )
    return lignes


def _periode_lisible(debut, fin):
    if debut and fin:
        return f"Du {debut.strftime('%d/%m/%Y')} au {fin.strftime('%d/%m/%Y')}"
    if debut:
        return f"À partir du {debut.strftime('%d/%m/%Y')}"
    if fin:
        return f"Jusqu’au {fin.strftime('%d/%m/%Y')}"
    return "Toutes les dates"


def export_xlsx(debut=None, fin=None, logement_id=None):
    depenses = list(depenses_filtrees(debut, fin, logement_id))
    detail = bilan(debut, fin, logement_id)
    logement = None
    if logement_id:
        logement = Logement.objects.filter(pk=logement_id).first()

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Dépenses"
    feuille.append(COLONNES)
    bordure = _bordure()
    for depense in depenses:
        feuille.append([depense.date, None, None, depense.montant, None])
        ligne = feuille.max_row
        _remplir(feuille.cell(ligne, 2), depense.logement.nom)
        _remplir(feuille.cell(ligne, 3), depense.get_categorie_display())
        _remplir(feuille.cell(ligne, 5), depense.libelle)
        feuille.cell(ligne, 1).number_format = "DD/MM/YYYY"
        feuille.cell(ligne, 4).number_format = "#,##0"
        for cellule in feuille[ligne]:
            cellule.border = bordure
            cellule.font = Font(name="Calibri", size=11, color=ENCRE)
    derniere_depense = feuille.max_row
    total_ligne = feuille.max_row + 1
    feuille.cell(total_ligne, 3, "Total")
    feuille.cell(total_ligne, 4, sum(depense.montant for depense in depenses))
    feuille.cell(total_ligne, 4).number_format = "#,##0"
    for colonne in range(1, 6):
        cellule = feuille.cell(total_ligne, colonne)
        cellule.font = Font(bold=True, name="Calibri", size=11, color=PIN)
        cellule.fill = PatternFill("solid", fgColor=CARAMEL_DOUX)
    _style_entete(feuille, derniere_depense)

    synthese = classeur.create_sheet("Synthèse", 0)
    synthese.sheet_properties.tabColor = CARAMEL
    synthese["A1"] = "Synthèse"
    synthese["A1"].font = Font(bold=True, name="Calibri", size=18, color=PIN)
    synthese["A2"] = _periode_lisible(debut, fin)
    synthese["A2"].font = Font(name="Calibri", size=12, color=ENCRE)
    if logement is not None:
        synthese["A3"] = f"Logement : {logement.nom}"
        synthese["A3"].font = Font(name="Calibri", size=12, color=ENCRE)
    synthese["A5"] = ""
    synthese["B5"] = "Revenus (FCFA)"
    synthese["C5"] = "Dépenses (FCFA)"
    synthese["D5"] = "Bénéfice (FCFA)"
    for cellule in synthese[5]:
        if cellule.value:
            cellule.fill = PatternFill("solid", fgColor=PIN)
            cellule.font = Font(bold=True, color=CREME, name="Calibri", size=11)
    synthese["A6"] = "Total"
    synthese["B6"] = detail["revenus"]
    synthese["C6"] = detail["depenses"]
    synthese["D6"] = detail["benefice"]
    _ecrire_bloc(synthese, 8, "Par logement", detail["par_logement"], "nom")
    depart_mois = 10 + len(detail["par_logement"])
    _ecrire_bloc(synthese, depart_mois, "Par mois", detail["par_mois"], "libelle")
    for colonne, largeur in enumerate((28, 20, 20, 20), start=1):
        synthese.column_dimensions[get_column_letter(colonne)].width = largeur
    for ligne in synthese.iter_rows(min_row=6, max_col=4):
        for cellule in ligne:
            if isinstance(cellule.value, int):
                cellule.number_format = "#,##0"
    synthese.page_setup.fitToPage = True
    synthese.page_setup.fitToWidth = 1
    synthese.page_setup.fitToHeight = 1
    synthese.oddHeader.left.text = "Chez Nous"
    synthese.freeze_panes = "A6"

    classeur.properties.title = "Dépenses — Chez Nous"
    classeur.properties.creator = "Chez Nous"
    classeur.active = synthese
    tampon = io.BytesIO()
    classeur.save(tampon)
    return tampon.getvalue()


def _ecrire_bloc(feuille, ligne, titre, entrees, champ):
    feuille.cell(ligne, 1, titre).font = Font(bold=True, name="Calibri", size=13, color=PIN)
    entete = ligne + 1
    feuille.cell(entete, 1, "Libellé")
    feuille.cell(entete, 2, "Revenus (FCFA)")
    feuille.cell(entete, 3, "Dépenses (FCFA)")
    feuille.cell(entete, 4, "Bénéfice (FCFA)")
    for cellule in feuille[entete]:
        cellule.fill = PatternFill("solid", fgColor=PIN)
        cellule.font = Font(bold=True, color=CREME, name="Calibri", size=11)
    if not entrees:
        feuille.cell(entete + 1, 1, "Aucune donnée sur cette période.")
        return
    for decalage, entree in enumerate(entrees, start=1):
        feuille.cell(entete + decalage, 1, entree[champ])
        feuille.cell(entete + decalage, 2, entree["revenus"])
        feuille.cell(entete + decalage, 3, entree["depenses"])
        feuille.cell(entete + decalage, 4, entree["benefice"])
        for colonne in range(1, 5):
            cellule = feuille.cell(entete + decalage, colonne)
            cellule.font = Font(name="Calibri", size=11, color=ENCRE)
            cellule.border = _bordure()
            if isinstance(cellule.value, str) and cellule.value[:1] in ("=", "+", "-", "@"):
                cellule.data_type = "s"
