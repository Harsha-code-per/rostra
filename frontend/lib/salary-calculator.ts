/**
 * The pay demo on the landing page: a full month in Karnataka. Real payslips come from the API.
 * Mirrors backend/app/services/payroll_service.py; holds from ₹30,000 a month, above the ESI limit.
 */
export function calculateSalaryStructure(wage: number) {
  const basic = wage * 0.5;
  const hra = basic * 0.5;
  const pf = Math.round(Math.min(wage - hra, 25_000) * 0.12);
  const professionalTax = 200;
  return { basic, hra, pf, professionalTax, netSalary: wage - pf - professionalTax };
}
