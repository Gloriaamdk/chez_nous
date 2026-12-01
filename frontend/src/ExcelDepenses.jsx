import { useEffect, useRef, useState } from 'react'
import {
  apercuDepenses,
  exporterDepenses,
  formatFcfa,
  importerDepenses,
  telechargerModeleDepenses,
} from './api.js'
import { formatDate, messageErreur } from './format.js'
import { Alerte } from './interface.jsx'

function resumeApercu(resume) {
  if (!resume) {
    return ''
  }
  const valides = resume.valides === 1 ? '1 ligne valide' : `${resume.valides} lignes valides`
  const doublons = resume.doublons === 0
    ? ''
    : resume.doublons === 1
      ? ', dont 1 doublon probable'
      : `, dont ${resume.doublons} doublons probables`
  const erreurs = resume.erreurs === 0
    ? ''
    : resume.erreurs === 1
      ? ' 1 ligne en erreur.'
      : ` ${resume.erreurs} lignes en erreur.`
  return `${valides}${doublons}.${erreurs}`
}

export default function ExcelDepenses({ logements, onChange, onOccupe }) {
  const fichierRef = useRef(null)
  const [ecran, setEcran] = useState('boutons')
  const [apercu, setApercu] = useState(null)
  const [coches, setCoches] = useState({})
  const [erreur, setErreur] = useState('')
  const [message, setMessage] = useState('')
  const [occupation, setOccupation] = useState('')
  const [exportFiltre, setExportFiltre] = useState({ debut: '', fin: '', logement: '' })

  useEffect(() => {
    onOccupe?.(ecran !== 'boutons')
  }, [ecran, onOccupe])

  function fermer() {
    setEcran('boutons')
    setApercu(null)
    setCoches({})
    setErreur('')
    window.scrollTo(0, 0)
  }

  async function choisirFichier(evenement) {
    const fichier = evenement.target.files?.[0]
    evenement.target.value = ''
    if (!fichier) {
      return
    }
    setErreur('')
    setMessage('')
    setOccupation('lecture')
    try {
      const resultat = await apercuDepenses(fichier)
      const selection = {}
      for (const ligne of resultat.lignes) {
        selection[ligne.numero] = ligne.selectionnee
      }
      setApercu(resultat)
      setCoches(selection)
      setEcran('apercu')
      window.scrollTo(0, 0)
    } catch (error) {
      setErreur(messageErreur(error, 'Ce fichier n’a pas pu être lu.'))
    } finally {
      setOccupation('')
    }
  }

  function basculer(numero) {
    setCoches((actuel) => ({ ...actuel, [numero]: !actuel[numero] }))
  }

  async function confirmer() {
    const lignes = (apercu?.lignes || [])
      .filter((ligne) => ligne.valide && coches[ligne.numero])
      .map((ligne) => ({
        numero: ligne.numero,
        date: ligne.date,
        logement: ligne.logement,
        categorie: ligne.categorie,
        montant: ligne.montant,
        note: ligne.note,
        accepter_doublon: ligne.doublon,
      }))
    if (lignes.length === 0) {
      setErreur('Cochez au moins une ligne valide.')
      return
    }
    setErreur('')
    setOccupation('import')
    try {
      const resultat = await importerDepenses(lignes)
      await onChange()
      const importees = resultat.importees
      const ignorees = resultat.ignorees
      let texte = importees === 1 ? '1 dépense importée.' : `${importees} dépenses importées.`
      if (ignorees > 0) {
        texte += ignorees === 1
          ? ' 1 doublon laissé de côté.'
          : ` ${ignorees} doublons laissés de côté.`
      }
      setMessage(texte)
      setEcran('boutons')
      setApercu(null)
      window.scrollTo(0, 0)
    } catch (error) {
      setErreur(messageErreur(error, 'L’import n’a pas abouti. Rien n’a été enregistré.'))
    } finally {
      setOccupation('')
    }
  }

  async function telechargerModele() {
    setErreur('')
    setMessage('')
    setOccupation('modele')
    try {
      await telechargerModeleDepenses()
    } catch (error) {
      setErreur(messageErreur(error, 'Le modèle n’a pas pu être téléchargé.'))
    } finally {
      setOccupation('')
    }
  }

  async function exporter(evenement) {
    evenement.preventDefault()
    setErreur('')
    setMessage('')
    setOccupation('export')
    try {
      await exporterDepenses(exportFiltre)
      setMessage('Le fichier Excel est téléchargé.')
      setEcran('boutons')
      window.scrollTo(0, 0)
    } catch (error) {
      setErreur(messageErreur(error, 'L’export n’a pas abouti.'))
    } finally {
      setOccupation('')
    }
  }

  const nombreCoche = (apercu?.lignes || []).filter(
    (ligne) => ligne.valide && coches[ligne.numero],
  ).length

  if (ecran === 'apercu' && apercu) {
    return (
      <div className="outil-excel">
        <button className="retour" type="button" onClick={fermer}>
          ← Argent
        </button>
        <h1>Aperçu</h1>
        <p className="chapo">{resumeApercu(apercu.resume)}</p>
        {erreur ? <Alerte>{erreur}</Alerte> : null}
        <ul className="cartes">
          {apercu.lignes.map((ligne) => {
            const classe = ligne.valide
              ? ligne.doublon
                ? 'carte apercu-doublon'
                : 'carte'
              : 'carte apercu-erreur'
            return (
              <li key={ligne.numero} className={classe}>
                <div className="carte-entete">
                  <h3>Ligne {ligne.numero}</h3>
                  {ligne.valide ? (
                    <strong>{formatFcfa(ligne.montant)}</strong>
                  ) : (
                    <span className="badge badge-annulee">À corriger</span>
                  )}
                </div>
                <p className="lieu">
                  {[ligne.logement_nom, ligne.categorie_libelle].filter(Boolean).join(' · ')}
                </p>
                {ligne.date ? <p className="dates">{formatDate(ligne.date)}</p> : null}
                {ligne.note ? <p>{ligne.note}</p> : null}
                {ligne.erreurs.map((texte) => (
                  <p key={texte} className="texte-erreur">{texte}</p>
                ))}
                {ligne.avertissement ? <p>{ligne.avertissement}</p> : null}
                {ligne.valide ? (
                  <label className="case">
                    <input
                      type="checkbox"
                      checked={Boolean(coches[ligne.numero])}
                      onChange={() => basculer(ligne.numero)}
                    />
                    <span>{ligne.doublon ? 'Importer quand même' : 'Importer cette ligne'}</span>
                  </label>
                ) : null}
              </li>
            )
          })}
        </ul>
        <button
          type="button"
          className="bouton bouton-large"
          onClick={confirmer}
          disabled={Boolean(occupation) || nombreCoche === 0}
        >
          {occupation
            ? 'Import…'
            : nombreCoche === 1
              ? 'Importer 1 ligne'
              : `Importer ${nombreCoche} lignes`}
        </button>
      </div>
    )
  }

  if (ecran === 'export') {
    return (
      <form className="formulaire" onSubmit={exporter}>
        <button className="retour" type="button" onClick={fermer}>
          ← Argent
        </button>
        <h2>Exporter en Excel</h2>
        <p className="aide">
          Le fichier contient les dépenses et une feuille Synthèse : revenus, dépenses
          et bénéfice, par logement et par mois. Laissez les dates vides pour tout exporter.
        </p>
        {erreur ? <Alerte>{erreur}</Alerte> : null}
        <label>
          Logement
          <select
            value={exportFiltre.logement}
            onChange={(evenement) => setExportFiltre({ ...exportFiltre, logement: evenement.target.value })}
          >
            <option value="">Tous les logements</option>
            {logements.map((logement) => (
              <option key={logement.id} value={logement.id}>{logement.nom}</option>
            ))}
          </select>
        </label>
        <label>
          Du
          <input
            type="date"
            value={exportFiltre.debut}
            onChange={(evenement) => setExportFiltre({ ...exportFiltre, debut: evenement.target.value })}
          />
        </label>
        <label>
          Au
          <input
            type="date"
            value={exportFiltre.fin}
            onChange={(evenement) => setExportFiltre({ ...exportFiltre, fin: evenement.target.value })}
          />
        </label>
        <button type="submit" className="bouton" disabled={Boolean(occupation)}>
          {occupation ? 'Préparation…' : 'Télécharger'}
        </button>
      </form>
    )
  }

  return (
    <div className="outil-excel">
      {message ? <Alerte info>{message}</Alerte> : null}
      {erreur ? <Alerte>{erreur}</Alerte> : null}
      <p className="aide">
        Le modèle propose vos logements et les catégories. L’aperçu signale les erreurs
        avant d’enregistrer.
      </p>
      <div className="outils">
        <button
          type="button"
          className="bouton"
          onClick={() => fichierRef.current?.click()}
          disabled={Boolean(occupation)}
        >
          {occupation === 'lecture' ? 'Lecture du fichier…' : 'Importer depuis Excel'}
        </button>
        <button
          type="button"
          className="bouton bouton-secondaire"
          onClick={telechargerModele}
          disabled={Boolean(occupation)}
        >
          {occupation === 'modele' ? 'Téléchargement…' : 'Télécharger le modèle'}
        </button>
        <button
          type="button"
          className="bouton bouton-secondaire"
          onClick={() => {
            setErreur('')
            setMessage('')
            setEcran('export')
            window.scrollTo(0, 0)
          }}
          disabled={Boolean(occupation)}
        >
          Exporter en Excel
        </button>
      </div>
      <input
        ref={fichierRef}
        className="fichier-cache"
        type="file"
        accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
        onChange={choisirFichier}
      />
    </div>
  )
}
