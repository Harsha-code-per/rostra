import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { LogoMark } from "@/components/landing/LogoMark";
import landing from "@/components/landing/landing.module.css";
import { PriyaRecord } from "@/components/trust/PriyaRecord";
import styles from "@/components/trust/trust.module.css";

export const metadata: Metadata = {
  title: "Trust",
  description: "Who can see what in Rostra, how companies are kept apart, and what we do not offer yet.",
};
export const viewport: Viewport = { themeColor: "#14142e" };

/** Every statement here describes how the product behaves today. If the behaviour changes, change the words. */
export default function TrustPage() {
  return (
    <div className={`${landing.film} ${styles.page}`}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:font-semibold focus:text-[#10113a]">Skip to content</a>

      <nav className={landing.nav} aria-label="Primary">
        <Link className={landing.logo} href="/"><LogoMark />Rostra</Link>
        <Link className={landing.wide} href="/#product">Product</Link>
        <Link className={landing.wide} href="/#pricing">Pricing</Link>
        <Link className={landing.wide} href="/trust" aria-current="page">Trust</Link>
        <Link href="/login">Sign in</Link>
        <Link className={landing.button} href="/contact">Request a workspace</Link>
      </nav>

      <main id="main">
        <header className={styles.hero}>
          <div>
            <h1>What Priya earns is between her and HR.</h1>
            <p>You are trusting us with salaries, home addresses and sick days. Pick who is looking, and see what they get.</p>
          </div>
          <PriyaRecord />
        </header>

        <div className={styles.answers}>
          <section>
            <h2>Can another company ever see us?</h2>
            <div>
              <p>No. Each company has its own workspace, and every request is checked against the company of the person who is signed in.</p>
              <p>We don’t take that on faith. Each time we change Rostra, automated tests set up two companies and try to reach one from the other.</p>
            </div>
          </section>

          <section>
            <h2>Can you see our data?</h2>
            <div>
              <p>Not through Rostra. Our console can open or suspend a workspace, change its plan, and switch off two-step sign-in for an admin who lost their phone. It can also delete a suspended workspace for good, when a company leaves. It cannot show an employee, an attendance sheet or a payslip. Everything we do to your workspace is in your change log.</p>
              <p>We do run the database underneath, as every online service does, so the two of us who built Rostra could technically reach it.</p>
            </div>
          </section>

          <section>
            <h2>Can I see who looked at my record?</h2>
            <div>
              <p>Yes. When HR or an admin opens your payslip, or changes your pay, role or details, Rostra writes down who did it and when. You see those entries on your own profile, and nobody can edit them in Rostra.</p>
              <p>Once HR closes a month, its payslips stop changing. Only an admin can reopen the month, and that is written down too.</p>
            </div>
          </section>

          <section>
            <h2>What does the AI get to see?</h2>
            <div>
              <p>Nothing, until your admin turns it on. Then an assistant sees what the person asking may see, and no more. An employee cannot get a colleague’s salary out of it, because Rostra never hands it over to the AI in the first place.</p>
              <p>You choose the AI provider and use your own account with it. The question and the data needed to answer it go there. We don’t store the conversation. We encrypt your key and never show it again.</p>
              <p>People can also connect an assistant of their own, such as Claude, if you allow it. It can only read unless they tick otherwise, and they can cut it off at any time. When HR looks at a payslip through an assistant, the log says so.</p>
              <p>In Rostra itself, the assistant can prepare a leave request or an approval. Nothing happens until the person presses Confirm.</p>
            </div>
          </section>

          <section>
            <h2>What happens when someone leaves?</h2>
            <div>
              <p>HR sets their last working day. Their open session stops working and they can’t sign in again. Their records stay with you.</p>
              <p>HR can do this for employees. Only an admin can do it for HR.</p>
            </div>
          </section>

          <section>
            <h2>How are accounts protected?</h2>
            <div>
              <ul>
                <li>We store a one-way bcrypt hash of each password, never the password itself.</li>
                <li>New people get a one-time password and can do nothing with it except choose their own. It stops working after 7 days.</li>
                <li>Changing a password ends every session that was already open.</li>
                <li>Sessions end after 24 hours. Password reset links work once, for an hour.</li>
                <li>Two-step sign-in is available to everyone: a code from your phone, on top of the password. A company can require it. We store its key encrypted.</li>
                <li>We store PAN, UAN and bank account numbers encrypted and show only the last four characters. Only HR can change them, and the person gets a message every time.</li>
                <li>Ten wrong passwords or codes for one account within 15 minutes, and it has to wait, wherever the attempts come from.</li>
                <li>Nobody can give themselves a higher role.</li>
              </ul>
            </div>
          </section>

          <section>
            <h2>Can we take our data with us?</h2>
            <div>
              <p>Yes, at any time and without asking us. An admin downloads everything as spreadsheets: people, attendance, leave, pay, payslips and the change log.</p>
            </div>
          </section>

          <section>
            <h2>What don’t you have yet?</h2>
            <div>
              <p>Outside certification such as ISO 27001. If your company needs it, tell us before you sign up.</p>
            </div>
          </section>
        </div>

        <footer className={styles.end}>
          <h2>Ask us anything else.</h2>
          <p>The request form has room for questions, and a person reads every one.</p>
          <Link className={`${landing.button} ${landing.blue}`} href="/contact">Request a workspace</Link>
          <small>Photograph from a film by Adrian Frentescu, on Pexels. © 2026 Harshavardhan K and Cholan Kinnera.</small>
        </footer>
      </main>
    </div>
  );
}
