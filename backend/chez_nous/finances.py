"""Totaux calculés par Django : revenus encaissés, dépenses, bénéfice."""

from django.db.models import Sum
from django.db.models.functions import TruncMonth

from .models import Depense, Echeance, Logement, Paiement
from .rapports import MOIS


def _total(queryset):
    return queryset.aggregate(total=Sum("montant"))["total"] or 0


def _cle_mois(valeur):
    if valeur is None:
        return None
    if hasattr(valeur, "hour"):
        valeur = valeur.date()
    return (valeur.year, valeur.month)


def depenses_filtrees(debut=None, fin=None, logement_id=None):
    queryset = Depense.objects.select_related("logement")
    if logement_id:
        queryset = queryset.filter(logement_id=logement_id)
    if debut:
        queryset = queryset.filter(date__gte=debut)
    if fin:
        queryset = queryset.filter(date__lte=fin)
    return queryset.order_by("date", "id")


def bilan(debut=None, fin=None, logement_id=None):
    """Revenus, dépenses et bénéfice, au total, par logement et par mois.

    Le revenu est l’argent encaissé sur un séjour qui n’est pas annulé.
    L’encaissé d’un séjour annulé reste à part : il n’entre pas dans le bénéfice.
    """
    paiements = Paiement.objects.filter(reservation__annulee=False)
    depenses = Depense.objects.all()
    logements = Logement.objects.all()
    if logement_id:
        paiements = paiements.filter(reservation__logement_id=logement_id)
        depenses = depenses.filter(logement_id=logement_id)
        logements = logements.filter(pk=logement_id)
    if debut:
        paiements = paiements.filter(date__gte=debut)
        depenses = depenses.filter(date__gte=debut)
    if fin:
        paiements = paiements.filter(date__lte=fin)
        depenses = depenses.filter(date__lte=fin)

    revenus_par_logement = {
        ligne["reservation__logement_id"]: ligne["total"]
        for ligne in paiements.values("reservation__logement_id").annotate(total=Sum("montant"))
    }
    depenses_par_logement = {
        ligne["logement_id"]: ligne["total"]
        for ligne in depenses.values("logement_id").annotate(total=Sum("montant"))
    }
    par_logement = []
    for logement in logements:
        revenus = revenus_par_logement.get(logement.id, 0)
        sorties = depenses_par_logement.get(logement.id, 0)
        par_logement.append(
            {
                "id": str(logement.id),
                "nom": logement.nom,
                "revenus": revenus,
                "depenses": sorties,
                "benefice": revenus - sorties,
            }
        )

    revenus_mois = {}
    for ligne in paiements.annotate(mois=TruncMonth("date")).values("mois").annotate(total=Sum("montant")):
        cle = _cle_mois(ligne["mois"])
        if cle:
            revenus_mois[cle] = ligne["total"]
    depenses_mois = {}
    for ligne in depenses.annotate(mois=TruncMonth("date")).values("mois").annotate(total=Sum("montant")):
        cle = _cle_mois(ligne["mois"])
        if cle:
            depenses_mois[cle] = ligne["total"]

    par_mois = []
    for annee, mois in sorted(set(revenus_mois) | set(depenses_mois), reverse=True):
        revenus = revenus_mois.get((annee, mois), 0)
        sorties = depenses_mois.get((annee, mois), 0)
        par_mois.append(
            {
                "annee": annee,
                "mois": mois,
                "libelle": f"{MOIS[mois - 1]} {annee}",
                "revenus": revenus,
                "depenses": sorties,
                "benefice": revenus - sorties,
            }
        )

    revenus = sum(ligne["revenus"] for ligne in par_logement)
    sorties = sum(ligne["depenses"] for ligne in par_logement)
    return {
        "revenus": revenus,
        "depenses": sorties,
        "benefice": revenus - sorties,
        "par_logement": par_logement,
        "par_mois": par_mois,
    }


def synthese_financiere():
    # Une réservation annulée ne compte plus dans le prévu ni dans le reste.
    # L'argent déjà encaissé sur ce séjour est isolé : il ne diminue pas
    # ce que les autres séjours doivent encore rapporter.
    confirmees = {"reservation__annulee": False}
    prevu = _total(Echeance.objects.filter(**confirmees))
    encaisse = _total(Paiement.objects.filter(**confirmees))
    encaisse_annule = _total(Paiement.objects.filter(reservation__annulee=True))
    detail = bilan()
    return {
        "montant_prevu": prevu,
        "montant_encaisse": encaisse,
        "reste_a_recevoir": prevu - encaisse,
        "depenses": detail["depenses"],
        "montant_encaisse_annule": encaisse_annule,
        "revenus": detail["revenus"],
        "benefice_net": detail["benefice"],
        "par_logement": detail["par_logement"],
        "par_mois": detail["par_mois"],
    }
