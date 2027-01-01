import { cloths } from "./cloth";
import type { Book } from "./shelf";

// Invented titles and names, the same ones the demo database uses for its fictional authors.
const TITLES = "La Cité des brumes|Nebelgrenze|Ciudad sin sombra|Le Serment d'hiver|Das stille Archiv|El último faro|Les Jardins de verre|Kaltes Ufer|La casa del eco".split("|");
const NAMES = "Élodie Marchenoir|Jorinde Falkenrath|Itzel Montebravo|Bastien Corvalle|Lennart Brausewitz|Darío Valdespina|Maëlle Trévigne|Maren Tannhöver|Ximena Arcoverde|Octave Lormeuil|Korbinian Ellerstedt|Leandro Quirosa|Ysaline Dufresnoy|Svea Rautenfeld|Renata Solórzabal|Corentin Vauquelaire|Thore Winterhagen|Emiliano Tresguerra|Solène Aubrepierre|Annika Grauwald|Abril Cienfuentes".split("|");
const COLOURS = cloths(126);
/** Enough to fill a 4K screen from edge to edge. */
export const DEMO_BOOKS: Book[] = Array.from({ length: 126 }, (_, i) => ({ key: i, title: `${TITLES[i % 9]} ${Math.floor(i / 9) % 3 + 1}`, caption: `by ${NAMES[i % 21]}`, tall: 0.35 + 0.6 * Math.abs(Math.sin(i * 1.7 + 0.6)), thick: Math.abs(Math.sin(i * 2.9 + 1)), cloth: COLOURS[i] }));

/** The demo database's own score for this fictional author. */
export const EXAMPLE = { name: "Élodie Marchenoir", total: 79.3, rows: [
  { label: "Genre relevance", points: 25, max: 25, reason: "Primary genre romance is a campaign target" },
  { label: "Published writing experience", points: 15, max: 20, reason: "3 works on record, latest 2025" },
  { label: "Serial storytelling potential", points: 16, max: 20, reason: "3 works carry a series marker; published 3+ works inside five years" },
  { label: "Language and market fit", points: 15, max: 15, reason: "France matches the campaign; writes in French" },
  { label: "Data completeness", points: 8.3, max: 10, reason: "Missing contact route" },
] };
