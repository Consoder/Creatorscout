"use client";
import { Popover } from "@astryxdesign/core/Popover";
import { usePathname } from "next/navigation";

/** Why each page is there, what it gives you, and the first thing to do. Shown by the "i" beside the page's name. */
export const ABOUT: Record<string, [why: string, get: string, first: string]> = {
  "/creators": ["Every writer we found is in this list.", "You can see who fits best, and open any writer to read all about them.", "Type a name, or pick a country or a story type."],
  "/campaigns": ["A campaign is one saved search, like German thriller writers.", "New writers come in by themselves. You do not search one by one.", "Press New campaign and pick a country and a story type."],
  "/research": ["These writers still need a person to look at them.", "You only say yes to writers who really fit.", "Open the first writer, check the facts, then say yes or no."],
  "/outreach": ["All letters are kept here, from first draft to sent.", "You can read, fix and approve a letter before it goes out.", "Open To review and read the first letter."],
  "/conversations": ["Every talk with a writer is in one place.", "You see what the writer said, and can write back.", "Pick a name to read the whole talk."],
  "/pipeline": ["This board shows how far each writer has come.", "You see at once where writers get stuck.", "Look for the tallest column. Help those writers next."],
  "/community": ["Writers who joined ask their questions here.", "No question is forgotten, and each gets a ready answer to check.", "Answer the oldest open question."],
  "/tasks": ["This is your to-do list.", "You never have to remember what comes next.", "Do the late ones first, then mark them done."],
  "/analytics": ["Charts that count what really happened.", "You see what works: who was found, who got a letter, who joined.", "Look at the biggest drop. That is what to fix."],
};

export function About({ title }: { title: string }) {
  const about = ABOUT[usePathname()];
  if (!about) return null;
  return <Popover label={`About ${title}`} width={320} placement="below" content={<dl className="about">{["Why is this here?", "What do I get?", "What do I do first?"].map((q, i) => <div key={q}><dt>{q}</dt><dd>{about[i]}</dd></div>)}</dl>}>
    <button type="button" className="about-open" aria-label={`What is ${title} for?`}>i</button>
  </Popover>;
}
