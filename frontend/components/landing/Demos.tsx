"use client";

import { useState } from "react";
import { calculateSalaryStructure } from "@/lib/salary-calculator";
import styles from "./landing.module.css";

const rupees = (n: number) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);

export function CheckInDemo() {
  const [state, setState] = useState({ in: false, message: "Go on, try it." });
  const toggle = () => {
    const time = new Date().toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    setState((s) => ({ in: !s.in, message: s.in ? `Checked out at ${time}.` : `You’re in. ${time}.` }));
  };
  return (
    <div className={styles.row}>
      <button type="button" className={styles.button} onClick={toggle}>{state.in ? "Check out" : "Check in"}</button>
      <span role="status">{state.message}</span>
    </div>
  );
}

export function LeaveDemo() {
  const [approved, setApproved] = useState(false);
  return (
    <div className={styles.row}>
      <button type="button" className={`${styles.button} ${styles.blue}`} aria-disabled={approved} onClick={() => setApproved(true)}>
        {approved ? "2 days approved" : "Approve Priya’s request"}
      </button>
      <span role="status" className="sr-only">{approved && "2 days approved"}</span>
    </div>
  );
}

export function PayDemo() {
  const [wage, setWage] = useState(60000);
  const pay = calculateSalaryStructure(wage);
  return (
    <div className={styles.pay}>
      <label htmlFor="wage">Take-home on {rupees(wage)} a month</label>
      <output htmlFor="wage">{rupees(pay.netSalary)}</output>
      <input id="wage" type="range" min={30000} max={200000} step={5000} value={wage} aria-valuetext={rupees(wage)} onChange={(e) => setWage(Number(e.target.value))} />
      <small>Basic {rupees(pay.basic)}, HRA {rupees(pay.hra)}, less PF {rupees(pay.pf)} and professional tax {rupees(pay.professionalTax)} in Karnataka</small>
    </div>
  );
}
