import { formatFcfa } from './api.js'
import { capitale } from './format.js'

function Montant({ valeur }) {
  return (
    <strong className={valeur < 0 ? 'montant-negatif' : undefined}>
      {formatFcfa(valeur)}
    </strong>
  )
}

export function DetailsBilan({ bilan, limiteMois = 0 }) {
  if (!bilan) {
    return null
  }
  const logements = bilan.par_logement || []
  const tousLesMois = bilan.par_mois || []
  const mois = limiteMois > 0 ? tousLesMois.slice(0, limiteMois) : tousLesMois
  if (logements.length === 0 && mois.length === 0) {
    return null
  }

  return (
    <div className="bilan">
      {logements.length > 0 ? (
        <>
          <h2 className="sous-titre">Par logement</h2>
          <ul className="cartes">
            {logements.map((ligne) => (
              <li key={ligne.id} className="carte">
                <h3>{ligne.nom}</h3>
                <p className="ligne-montant">
                  <span>Revenus</span>
                  <Montant valeur={ligne.revenus} />
                </p>
                <p className="ligne-montant">
                  <span>Dépenses</span>
                  <Montant valeur={ligne.depenses} />
                </p>
                <p className="ligne-montant">
                  <span>Bénéfice</span>
                  <Montant valeur={ligne.benefice} />
                </p>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {mois.length > 0 ? (
        <>
          <h2 className="sous-titre">Par mois</h2>
          <ul className="cartes">
            {mois.map((ligne) => (
              <li key={`${ligne.annee}-${ligne.mois}`} className="carte">
                <h3>{capitale(ligne.libelle)}</h3>
                <p className="ligne-montant">
                  <span>Revenus</span>
                  <Montant valeur={ligne.revenus} />
                </p>
                <p className="ligne-montant">
                  <span>Dépenses</span>
                  <Montant valeur={ligne.depenses} />
                </p>
                <p className="ligne-montant">
                  <span>Bénéfice</span>
                  <Montant valeur={ligne.benefice} />
                </p>
              </li>
            ))}
          </ul>
          {limiteMois > 0 && tousLesMois.length > mois.length ? (
            <p className="aide">Les mois plus anciens sont dans Argent.</p>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
