export type Role = "SUPER_ADMIN" | "ADMIN" | "HR" | "EMPLOYEE";
export type EmployeeStatus = "ACTIVE" | "ON_LEAVE" | "TERMINATED";
export type AttendanceStatus = "PRESENT" | "ABSENT" | "HALF_DAY" | "ON_LEAVE";
export type LeaveType = "PAID" | "SICK" | "CASUAL" | "UNPAID";
export type LeaveWithAllowance = Exclude<LeaveType, "UNPAID">;
export type LeaveStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";

export interface EmergencyContact {
  name: string;
  relationship: string;
  phone: string;
}

export interface Employee {
  id: string;
  userId: string;
  employeeId: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  department: string;
  designation: string;
  joiningDate: string;
  status: EmployeeStatus;
  avatarUrl: string;
  address: string;
  emergencyContact: EmergencyContact;
  wage: number;
  /** Monthly income tax HR has set. Null when Rostra works it out. */
  tds: number | null;
  /** Only when it is not the company's state. */
  workState: string | null;
  lastWorkingDay: string | null;
  pfMember: boolean;
  ptExempt: boolean;
}

export interface ImportResult {
  people: { line: number; name: string; email: string; employeeId: string; joiningDate: string | null; wage: number | null; problems: string[]; link: string | null }[];
  saved: boolean;
  emailed: boolean;
}

export interface AttendanceRecord {
  id: string;
  employeeId: string;
  employeeName?: string;
  department?: string;
  workDate: string;
  checkIn: string | null;
  checkOut: string | null;
  totalHours: number;
  status: AttendanceStatus;
  notes?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  department: string;
  avatarUrl: string;
  leaveType: LeaveType;
  startDate: string;
  endDate: string;
  totalDays: number;
  halfDay: boolean;
  reason: string;
  status: LeaveStatus;
  hrComments?: string;
  reviewedBy?: string;
  reviewedAt?: string;
  createdAt: string;
}

export interface LeaveBalance {
  /** The yearly allowance plus `carried` and `adjusted`. */
  allocated: number;
  carried: number;
  adjusted: number;
  used: number;
  pending: number;
  remaining: number;
}

export interface NotificationItem {
  id: string;
  userId: string;
  type: string;
  title: string;
  message: string;
  isRead: boolean;
  createdAt: string;
}

export interface CompanyTenant {
  id: string;
  name: string;
  slug: string;
  domain: string;
  plan: "Starter" | "Growth" | "Enterprise";
  adminName: string;
  adminEmail: string;
  employeeCount: number;
  status: "ACTIVE" | "PENDING_SETUP" | "SUSPENDED";
  maxEmployees: number | null;
  createdAt: string;
}

export interface CompanyInquiry {
  id: string;
  companyName: string;
  contactName: string;
  workEmail: string;
  phone: string;
  teamSize: string;
  planInterest: "Starter" | "Growth" | "Enterprise";
  message: string;
  status: "NEW" | "PROVISIONED" | "CONTACTED";
  createdAt: string;
}

export interface UserSession {
  id: string;
  email: string;
  role: Role;
  employee: Employee;
  token: string;
  mustChangePassword?: boolean;
  /** The company requires two-step sign-in and this person has not set it up. */
  mustSetUpTwoStep?: boolean;
  companyId?: string;
  companyName?: string;
}


export interface PayLine {
  key: string;
  label: string;
  amount: number;
  why: string;
}

export interface PayBreakdown {
  wage: number;
  earnings: PayLine[];
  deductions: PayLine[];
  employer: PayLine[];
  grossSalary: number;
  totalDeductions: number;
  netSalary: number;
}

export interface Payslip extends PayBreakdown {
  employeeId: string;
  employeeName: string;
  department: string;
  designation: string;
  joiningDate: string;
  companyName: string;
  companyAddress: string | null;
  month: number;
  year: number;
  /** An estimate follows attendance until HR closes the month. A final payslip never changes. */
  status: "ESTIMATE" | "FINAL";
  finalizedAt: string | null;
  attendanceSummary: {
    daysInMonth: number;
    employedDays: number;
    workingDays: number;
    presentDays: number;
    paidLeaveDays: number;
    lossOfPayDays: number;
    unrecordedDays: number;
    openDays: number;
    paidDays: number;
  };
}

export interface PayDetails {
  pan: string | null;
  uan: string | null;
  bankAccount: string | null;
  bankIfsc: string | null;
}

export interface OneOff {
  id: string;
  employeeId: string;
  employeeName: string;
  label: string;
  /** Below zero is taken off the pay. */
  amount: number;
}

export interface BankFile {
  payments: { employeeId: string; name: string; bankAccount: string; bankIfsc: string; amount: number }[];
  missing: string[];
}

export interface PayrollCheck {
  text: string;
  blocking: boolean;
  employeeId: string | null;
  employeeName: string | null;
}

export interface PayrollRegister {
  year: number;
  month: number;
  status: "OPEN" | "FINAL";
  finalizedBy: string | null;
  finalizedAt: string | null;
  payslips: Payslip[];
  checks: PayrollCheck[];
}

export interface Holiday {
  id: string;
  day: string;
  name: string;
}

export interface CompanySettings {
  name: string;
  registeredAddress: string | null;
  state: string | null;
  workWeek: "MON_FRI" | "MON_SAT" | "ALT_SAT";
  pfEnabled: boolean;
  pfCapped: boolean;
  esiEnabled: boolean;
  requireTwoStep: boolean;
  leaveDays: Record<LeaveWithAllowance, number>;
  /** Unused days that move into the next year, at most. */
  carryForward: Record<LeaveWithAllowance, number>;
}

export interface CompanySettingsView extends CompanySettings {
  holidays: Holiday[];
  states: { code: string; name: string; professionalTax: "calculated" | "none" | "unsupported" }[];
}

export interface AiConnection {
  provider: string;
  baseUrl: string | null;
  model: string;
  keyHint: string;
  audience: "EVERYONE" | "STAFF";
}

export interface AiSettings {
  connection: AiConnection | null;
  providers: { id: string; name: string }[];
}

/** Something the assistant wants to do. It happens only when the person confirms. */
export interface PreparedChange {
  tool: string;
  args: Record<string, unknown>;
  text: string;
}

export interface AssistantReply {
  text: string;
  used: string[];
  changes: PreparedChange[];
}

export interface ConnectPreview {
  app: string;
  sendsTo: string;
  wantsChange: boolean;
  allowed: boolean;
}

export interface MyConnections {
  allowed: boolean;
  address: string;
  connections: { id: string; app: string; mayChange: boolean; connectedAt: string; lastUsedAt: string | null }[];
}

export type AppAccess = "OFF" | "STAFF" | "EVERYONE";

export interface ActivityEvent {
  id: string;
  at: string;
  actor: string;
  action: string;
  summary: string;
  about: string | null;
}
