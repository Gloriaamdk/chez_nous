import secrets
import uuid
from datetime import datetime

from django.db.models import Prefetch
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from .airbnb import ErreurCalendrier, construire_ical, synchroniser_logement
from .depenses_excel import TYPE_XLSX, ErreurImport, analyser_fichier, export_xlsx, importer_lignes, modele_xlsx
from .finances import synthese_financiere
from .lecture_emails import etat_lecture, imap_configure
from .models import Depense, Logement, NuitOccupee, Paiement, Reservation, generer_jeton_ical
from .occupations import construire_tableau
from .pays import PAYS_PAR_CODE, pays_francais
from .rapports import construire_rapport
from .serializers import (
    DepenseSerializer,
    LogementSerializer,
    PaiementSerializer,
    ReservationSerializer,
)


def _date(valeur):
    try:
        return datetime.strptime(valeur, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@api_view(["GET"])
@permission_classes([AllowAny])
def status(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def referentiels(request):
    return Response(
        {
            "types": [
                {"valeur": valeur, "libelle": libelle}
                for valeur, libelle in Logement.Type.choices
            ],
            "pays": [
                {"code": code, "libelle": libelle} for code, libelle in pays_francais()
            ],
            "canaux": [
                {"valeur": valeur, "libelle": libelle}
                for valeur, libelle in Reservation.Canal.choices
            ],
            "modes": [
                {"valeur": valeur, "libelle": libelle}
                for valeur, libelle in Reservation.Mode.choices
            ],
            "natures_paiement": [
                {"valeur": valeur, "libelle": libelle}
                for valeur, libelle in Paiement.Nature.choices
            ],
            "categories_depense": [
                {"valeur": valeur, "libelle": libelle}
                for valeur, libelle in Depense.Categorie.choices
            ],
        }
    )


@api_view(["GET"])
def disponibilites(request):
    arrivee = _date(request.query_params.get("arrivee"))
    depart = _date(request.query_params.get("depart"))
    if not arrivee or not depart:
        return Response(
            {"detail": "Indiquez une date d’arrivée et une date de départ."},
            status=400,
        )
    if depart <= arrivee:
        return Response(
            {"detail": "Le départ doit être après l’arrivée."},
            status=400,
        )

    prises = set(
        NuitOccupee.objects.filter(date__gte=arrivee, date__lt=depart).values_list(
            "logement_id",
            flat=True,
        )
    )
    logements = []
    for logement in Logement.objects.all():
        occupe = logement.id in prises
        logements.append(
            {
                "id": logement.id,
                "nom": logement.nom,
                "type_libelle": logement.get_type_display(),
                "ville": logement.ville,
                "pays_libelle": PAYS_PAR_CODE.get(logement.pays, ""),
                "libre": not occupe,
            }
        )
    return Response({"arrivee": arrivee, "depart": depart, "logements": logements})


@api_view(["GET"])
def synthese(request):
    return Response(synthese_financiere())


@api_view(["GET"])
def tableau_de_bord(request):
    jour = timezone.localdate()
    logements = list(Logement.objects.all())
    reservations = list(Reservation.objects.select_related("logement"))
    return Response(construire_tableau(logements, reservations, jour, synthese_financiere()))


@api_view(["GET"])
def lecture_emails(request):
    le, resultat = etat_lecture()
    return Response(
        {
            "configuree": imap_configure(),
            "le": le,
            "resultat": resultat,
        }
    )


@api_view(["GET"])
def rapport(request):
    periode = request.query_params.get("periode", "mois")
    if periode not in {"semaine", "mois"}:
        return Response(
            {"detail": "Choisissez une période : semaine ou mois."},
            status=400,
        )
    jour = _date(request.query_params.get("date")) or timezone.localdate()
    logements = list(Logement.objects.all())
    reservations = list(Reservation.objects.all())
    paiements = list(Paiement.objects.select_related("reservation"))
    depenses = list(Depense.objects.all())
    return Response(
        construire_rapport(logements, reservations, paiements, depenses, periode, jour)
    )


def _calendrier_introuvable():
    return HttpResponse(
        "Calendrier introuvable.",
        status=404,
        content_type="text/plain; charset=utf-8",
    )


def calendrier_public(request, logement_id, jeton):
    """Lien iCal collé dans Airbnb. Public, mais le jeton n’est pas devinable."""
    if request.method != "GET":
        return HttpResponse(status=405)
    try:
        logement = Logement.objects.get(pk=logement_id)
    except Logement.DoesNotExist:
        return _calendrier_introuvable()
    attendu = logement.jeton_ical or ""
    if len(attendu) != len(jeton) or not secrets.compare_digest(attendu, jeton):
        return _calendrier_introuvable()
    reponse = HttpResponse(construire_ical(logement), content_type="text/calendar; charset=utf-8")
    reponse["Content-Disposition"] = 'inline; filename="calendrier.ics"'
    reponse["Cache-Control"] = "private, no-store"
    return reponse


class LogementViewSet(ModelViewSet):
    serializer_class = LogementSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        actives = Reservation.objects.filter(annulee=False)
        return Logement.objects.prefetch_related(
            Prefetch("reservations", queryset=actives, to_attr="reservations_actives")
        )

    @action(detail=True, methods=["post"], url_path="synchroniser")
    def synchroniser(self, request, pk=None):
        logement = self.get_object()
        if not (logement.url_ical_airbnb or "").strip():
            return Response(
                {"detail": "Indiquez d’abord l’adresse du calendrier Airbnb."},
                status=400,
            )
        try:
            synchroniser_logement(logement)
        except ErreurCalendrier as exc:
            return Response({"detail": str(exc)}, status=400)
        logement.refresh_from_db()
        return Response(self.get_serializer(logement).data)

    @action(detail=True, methods=["post"], url_path="nouveau-lien-ical")
    def nouveau_lien_ical(self, request, pk=None):
        logement = self.get_object()
        logement.jeton_ical = generer_jeton_ical()
        logement.save(update_fields=["jeton_ical"])
        return Response(self.get_serializer(logement).data)


class ReservationViewSet(ModelViewSet):
    queryset = Reservation.objects.select_related("logement").prefetch_related(
        "echeances",
        "paiements",
    )
    serializer_class = ReservationSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        reservation = self.get_object()
        if not reservation.annulee:
            reservation.annulee = True
            reservation.annulee_le = timezone.localdate()
            reservation.save(update_fields=["annulee", "annulee_le"])
        return Response(self.get_serializer(reservation).data)


class PaiementViewSet(ModelViewSet):
    queryset = Paiement.objects.select_related("reservation__logement")
    serializer_class = PaiementSerializer
    http_method_names = ["get", "post", "head", "options"]


class DepenseViewSet(ModelViewSet):
    queryset = Depense.objects.select_related("logement")
    serializer_class = DepenseSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @action(detail=False, methods=["get"], url_path="modele")
    def modele(self, request):
        reponse = HttpResponse(modele_xlsx(), content_type=TYPE_XLSX)
        reponse["Content-Disposition"] = 'attachment; filename="modele-depenses.xlsx"'
        reponse["Cache-Control"] = "private, no-store"
        return reponse

    @action(
        detail=False,
        methods=["post"],
        url_path="apercu",
        parser_classes=[MultiPartParser, FormParser],
    )
    def apercu(self, request):
        fichier = request.FILES.get("fichier")
        if fichier is None:
            return Response(
                {"detail": "Choisissez un fichier Excel (.xlsx) ou CSV (.csv)."},
                status=400,
            )
        try:
            apercu = analyser_fichier(fichier.name, fichier.read())
        except ErreurImport as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(apercu)

    @action(detail=False, methods=["post"], url_path="importer")
    def importer(self, request):
        try:
            importees, ignorees = importer_lignes(request.data.get("lignes"))
        except ErreurImport as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"importees": importees, "ignorees": ignorees})

    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request):
        try:
            debut, fin, logement_id = _filtres_export(request)
        except _FiltreInvalide as exc:
            return Response({"detail": str(exc)}, status=400)
        contenu = export_xlsx(debut, fin, logement_id)
        reponse = HttpResponse(contenu, content_type=TYPE_XLSX)
        reponse["Content-Disposition"] = 'attachment; filename="depenses.xlsx"'
        reponse["Cache-Control"] = "private, no-store"
        return reponse


class _FiltreInvalide(Exception):
    pass


def _filtres_export(request):
    debut = _date_filtre(request.query_params.get("debut"), "début")
    fin = _date_filtre(request.query_params.get("fin"), "fin")
    if debut and fin and fin < debut:
        raise _FiltreInvalide("La date de fin est avant la date de début.")
    brut = (request.query_params.get("logement") or "").strip()
    if not brut:
        return debut, fin, None
    try:
        identifiant = uuid.UUID(brut)
    except ValueError as exc:
        raise _FiltreInvalide("Ce logement est inconnu.") from exc
    if not Logement.objects.filter(pk=identifiant).exists():
        raise _FiltreInvalide("Ce logement est inconnu.")
    return debut, fin, identifiant


def _date_filtre(valeur, nom):
    if valeur is None or valeur == "":
        return None
    jour = _date(valeur)
    if jour is None:
        raise _FiltreInvalide(f"La date de {nom} n’est pas valide.")
    return jour
