import type { Viewport } from "next";
import Link from "next/link";
import { CheckInDemo, LeaveDemo, PayDemo } from "@/components/landing/Demos";
import { Headline } from "@/components/landing/Headline";
import { Film } from "@/components/landing/film/Film";
import styles from "@/components/landing/landing.module.css";
import { PLANS } from "@/lib/plans";

export const viewport: Viewport = { themeColor: "#2b2426" };

function LogoMark() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <g fill="currentColor">
        <rect x="4" y="30" width="15" height="28" rx="5" />
        <rect x="24.5" y="18" width="15" height="40" rx="5" />
        <rect x="45" y="38" width="15" height="20" rx="5" />
      </g>
      <circle cx="32" cy="7.5" r="6.5" fill="#ff6b3d" />
    </svg>
  );
}

/** `data-to` is the beat a link flies to; without JavaScript its href still works. */
export default function LandingPage() {
  return (
    <Film className={styles.film}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:font-semibold focus:text-[#10113a]">Skip to content</a>
      <div className={styles.poster} data-poster aria-hidden="true" />
      <canvas className={styles.canvas} data-film aria-hidden="true" />

      <nav className={styles.nav} data-nav aria-label="Primary">
        <a className={styles.logo} href="#top" data-to="0"><LogoMark />Rostra</a>
        <a className={styles.wide} href="#product" data-to="1">Product</a>
        <a className={styles.wide} href="#pricing" data-to="5">Pricing</a>
        <Link href="/login">Sign in</Link>
        <Link className={styles.button} href="/contact">Request a workspace</Link>
      </nav>

      <main id="main" className={styles.track} data-track>
        <span id="top" className={styles.marker} />
        <span id="product" className={styles.marker} />
        <span id="pricing" className={styles.marker} />

        <section className={`${styles.beat} ${styles.middle} ${styles.dawn}`} data-beat data-on="">
          <Headline as="h1" className={styles.hero} lines={["Count everyone in."]} />
          <p>Rostra runs attendance, leave and payroll for Indian teams. Scroll through one working day.</p>
          <div className={styles.row}><Link className={styles.button} href="/contact">Request a workspace</Link></div>
        </section>

        <section className={`${styles.beat} ${styles.low} ${styles.train}`} data-beat>
          <Headline lines={["The day starts", "with one tap."]} />
          <p>People check in from their phone or their desk. You see who is in, who is late and who forgot, as it happens.</p>
          <CheckInDemo />
        </section>

        <section className={`${styles.beat} ${styles.half} ${styles.office}`} data-beat>
          <Headline lines={["One desk is empty. Nobody has to ask why."]} />
          <p>Leave and attendance live in the same place, so the answer is there before the question.</p>
        </section>

        <section className={`${styles.beat} ${styles.middle} ${styles.top} ${styles.beach}`} data-beat>
          <Headline lines={["Priya is exactly where she should be."]} />
          <p>She asked for two days off. One tap says yes, and attendance and payroll know at once.</p>
          <LeaveDemo />
        </section>

        <section className={`${styles.beat} ${styles.half} ${styles.lamp}`} data-beat>
          <Headline lines={["Payday is just another quiet evening."]} />
          <p>Basic, HRA, PF and professional tax, worked out for you.</p>
          <PayDemo />
        </section>

        <section className={`${styles.beat} ${styles.middle} ${styles.night}`} data-beat>
          <Headline className={styles.finale} lines={["Tomorrow,", "count everyone in."]} />
          <div className={styles.row}>
            <Link className={styles.button} href="/contact">Request a workspace</Link>
            <a href="#top" data-to="0">Watch the day again</a>
          </div>
          <ul className={styles.plans} aria-label="Pricing">
            {PLANS.map((plan) => (
              <li key={plan.name}>
                <Link href={`/contact?plan=${plan.name}`}>{plan.name}</Link>
                <b>{plan.price}</b>
                <small>{plan.per}, {plan.cap.toLowerCase()}</small>
              </li>
            ))}
          </ul>
          <p className={styles.credits}>
            Filmed by Bhavesh Mariyappa, aksinfo7 universe, Adrian Frentescu, Karthick Gislen, dp singh Bhullar and Rajkumarrr comics, on Pexels.
            {" "}© 2026 Harshavardhan K and Cholan Kinnera.
          </p>
        </section>
      </main>

      <div className={`${styles.bar} ${styles.barTop}`} data-bar />
      <div className={`${styles.bar} ${styles.barBottom}`} data-bar />
      <div className={styles.tag} data-tag aria-hidden="true">Priya, on leave</div>
      <div className={styles.clock} data-clock aria-hidden="true">6:12 am</div>
    </Film>
  );
}
