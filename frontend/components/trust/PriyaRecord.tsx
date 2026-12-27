"use client";

import { useState } from "react";
import styles from "./trust.module.css";

/** Mirrors what the API returns to each role; backend tests hold it to this. Change both together. */
const VIEWERS = [
  { id: "colleague", label: "A colleague", sees: "directory", says: "Enough to find her and work with her. Nothing about her pay or her home." },
  { id: "priya", label: "Priya", sees: "all", says: "Everything Rostra holds about her. It is her record." },
  { id: "hr", label: "HR and admins", sees: "all", says: "The full record, because they run payroll and approve leave." },
  { id: "company", label: "Another company", sees: "none", says: "Nothing. To them, Priya does not exist." },
  { id: "rostra", label: "Rostra’s team", sees: "none", says: "Our console shows your company’s name, plan, headcount and main admin. It has no way to open Priya’s record." },
] as const;

const RECORD = [
  { field: "Name and role", value: "Priya Nair, Designer", directory: true },
  { field: "Work email", value: "priya@yourcompany.in", directory: true },
  { field: "Status", value: "On leave", directory: true },
  { field: "Phone", value: "98450 00000", directory: false },
  { field: "Home address", value: "Indiranagar, Bengaluru", directory: false },
  { field: "Emergency contact", value: "Arjun, brother", directory: false },
  { field: "Attendance and leave", value: "21 days in, 2 days off", directory: false },
  { field: "Salary and payslips", value: "₹60,000 a month", directory: false },
];

export function PriyaRecord() {
  const [id, setId] = useState<(typeof VIEWERS)[number]["id"]>("colleague");
  const viewer = VIEWERS.find((v) => v.id === id)!;

  return (
    <div className={styles.record}>
      <fieldset>
        <legend>Who is looking at Priya’s record?</legend>
        {VIEWERS.map((v) => (
          <label key={v.id}>
            <input type="radio" name="viewer" checked={v.id === id} onChange={() => setId(v.id)} />
            {v.label}
          </label>
        ))}
      </fieldset>
      <p role="status">{viewer.says}</p>
      <dl>
        {RECORD.map((r) => {
          const visible = viewer.sees === "all" || (viewer.sees === "directory" && r.directory);
          return (
            <div key={r.field} data-hidden={!visible || undefined}>
              <dt>{r.field}</dt>
              <dd>{visible ? r.value : "Not shown"}</dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}
