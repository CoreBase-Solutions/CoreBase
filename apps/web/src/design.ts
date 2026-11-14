import type { DataRow } from './api';

export type ModuleId =
  | 'hr'
  | 'crm'
  | 'projects'
  | 'helpdesk'
  | 'dashboard'
  | 'automation'
  | 'sales'
  | 'purchase'
  | 'inventory'
  | 'accounting'
  | 'maintenance'
  | 'fleet';
export type Metric = { value: string; label: string; badge?: string; tone?: string };
export type ModuleDesign = {
  title: string;
  tabs: string[];
  metrics: Metric[];
  chart: string;
  chartTitle: string;
  activityTitle: string;
  sideTitle: string;
  actions: [string, string, string];
  activity: string[];
  alerts: string[];
};
export const launcher: ModuleId[] = ['hr', 'crm', 'helpdesk', 'dashboard', 'automation'];
export const designs: Record<ModuleId, ModuleDesign> = {
  fleet: {
    title: 'Fleet',
    tabs: ['Vehicles', 'Services'],
    metrics: [],
    chart: '',
    chartTitle: '',
    activityTitle: '',
    sideTitle: '',
    actions: ['Add vehicle', 'Vehicles', 'Odometer history'],
    activity: [],
    alerts: [],
  },
  maintenance: {
    title: 'Maintenance',
    tabs: ['Repair requests', 'Equipment'],
    metrics: [],
    chart: '',
    chartTitle: '',
    activityTitle: '',
    sideTitle: '',
    actions: ['Report a problem', 'Add equipment', 'Repair requests'],
    activity: [],
    alerts: [],
  },
  projects: {
    title: 'Projects & Tasks',
    tabs: ['Projects', 'Board', 'My tasks'],
    metrics: [],
    chart: '',
    chartTitle: '',
    activityTitle: '',
    sideTitle: '',
    actions: ['New project', 'New task', 'My tasks'],
    activity: [],
    alerts: [],
  },
  hr: {
    title: 'HR',
    tabs: [
      'Payroll',
      'Employee Directory',
      'Recruitment',
      'Performance',
      'Leave Management',
      'Settings',
    ],
    metrics: [
      { value: '142', label: 'Total Headcount', badge: '+5% this month' },
      { value: '12', label: 'In Onboarding' },
      { value: '5', label: 'Pending Approval' },
      { value: '8', label: 'Active Listings' },
    ],
    chart: 'donut',
    chartTitle: 'Department Breakdown',
    activityTitle: 'Recent HR Activity',
    sideTitle: 'Pending Approvals',
    actions: ['Start Employee Onboarding', 'Post New Vacancy', 'Schedule Interview'],
    activity: [
      'Leave Approved: John Smith',
      'Performance Review: Sarah Jenkins',
      'Contract Signed: Alex Vance',
      'Onboarding Started: Maya Chen',
    ],
    alerts: [
      'Leave Request: Sarah Jenkins',
      'Contract Approval: Maya Chen',
      'Time-Off Request: Alex Vance',
    ],
  },
  crm: {
    title: 'CRM',
    tabs: ['Dashboard', 'Contacts', 'Companies', 'Deals / Pipeline', 'Tasks', 'Reports'],
    metrics: [
      { value: '2,450', label: 'Total Contacts', badge: '+120 this week' },
      { value: '$854k', label: 'Pipeline Value' },
      { value: '42', label: 'Active Deals' },
      { value: '8', label: 'Deals Won (MTD)', badge: '+2 from last month' },
    ],
    chart: 'pipeline',
    chartTitle: 'Sales Pipeline Stages',
    activityTitle: 'Recent Interactions',
    sideTitle: 'Upcoming Tasks',
    actions: ['Add New Contact', 'Create Deal', 'Log a Call'],
    activity: [
      'Call Logged: Discussed Q3 roadmap with Acme Corp.',
      'Deal Stage Moved: TechNova Inc. to Negotiation.',
      'Email Sent: Follow-up pricing to Sarah Jenkins.',
      'Note Added: Met with Global Industries at trade show.',
    ],
    alerts: [
      'Follow up on Acme Proposal - Today',
      'Send contract draft to TechNova - Tomorrow',
      'Introductory call with Global Ind. - Oct 12',
    ],
  },
  helpdesk: {
    title: 'Helpdesk',
    tabs: ['Dashboard', 'Tickets', 'Customers', 'Knowledge Base', 'SLAs', 'Reports'],
    metrics: [
      { value: '1,124', label: 'Total Tickets', badge: '+45 this week', tone: 'red' },
      { value: '38', label: 'Unresolved Tickets' },
      { value: '2.4h', label: 'Avg. Resolution Time', badge: '-15m' },
      { value: '94%', label: 'CSAT Score', badge: '+2%' },
    ],
    chart: 'donut',
    chartTitle: 'Tickets by Category',
    activityTitle: 'Ticket Activity',
    sideTitle: 'SLA Alerts',
    actions: ['Create New Ticket', 'View Unassigned (12)', 'Update Knowledge Base'],
    activity: [
      'Ticket #1042 Resolved: Password reset for Maya Chen.',
      'Ticket #1045 Escalated: Server latency issue in EU region.',
      'New Ticket #1046: Hardware replacement request.',
      'Customer Reply on #1039: Awaiting agent response.',
    ],
    alerts: [
      'Ticket #1038 - SLA breach in 15 mins',
      'Ticket #1040 - High priority unassigned',
      'Ticket #1035 - Waiting on customer for 48h',
    ],
  },
  dashboard: {
    title: 'DashBoard',
    tabs: ['Overview', 'Analytics', 'Financials', 'Activity Log', 'Integrations', 'Reports'],
    metrics: [
      { value: '$124.5k', label: 'Monthly Revenue', badge: '+8% this month' },
      { value: '42', label: 'Active Deals' },
      { value: '38', label: 'Open Tickets', badge: '-12% vs last week' },
      { value: '142', label: 'Total Headcount', badge: '3 in onboarding', tone: 'blue' },
    ],
    chart: 'line',
    chartTitle: 'Revenue & Growth',
    activityTitle: 'Global Activity Feed',
    sideTitle: 'System Health',
    actions: ['Generate Executive Report', 'Invite New User', 'Manage Integrations'],
    activity: [
      'Deal Won: Acme Corp ($50,000) closed by Sales.',
      'New Hire: Maya Chen started onboarding.',
      'Ticket Escalated: Server latency issue in EU.',
      'System Backup: Completed successfully at 03:00 AM.',
    ],
    alerts: [
      'All services operational (Uptime: 99.9%)',
      'API usage at 85% of monthly limit',
      'Latest security patch applied',
    ],
  },
  automation: {
    title: 'Message Automation',
    tabs: ['Dashboard', 'Campaigns', 'Templates', 'Chatbot Flows', 'Audiences', 'Reports'],
    metrics: [
      { value: '45.2k', label: 'Messages Sent', badge: '+12% this week' },
      { value: '68.4%', label: 'Avg. Open Rate', badge: '+2.1%' },
      { value: '14', label: 'Active Campaigns' },
      { value: '4.2%', label: 'Human Handoff Rate', badge: '-1.5%' },
    ],
    chart: 'bars',
    chartTitle: 'Engagement by Channel',
    activityTitle: 'Recent Automation Events',
    sideTitle: 'Automation Alerts',
    actions: ['Create New Campaign', 'Design Template', 'Edit Chatbot Flows'],
    activity: [
      "Campaign 'Q4 Promo' completed successfully.",
      "New audience segment 'Inactive Users' synced.",
      "Chatbot flow 'Support Intake' was updated.",
      "A/B Test 'Welcome Email' results are ready.",
    ],
    alerts: [
      'WhatsApp API approaching daily limit (85%)',
      '2 campaigns scheduled for dispatch today',
      "Email bounce rate spike detected in 'EU List'",
    ],
  },
  sales: generic('Sales', ['Overview', 'Orders', 'Quotes', 'Reports']),
  purchase: generic('Purchase', ['Overview', 'Orders', 'Vendors', 'Reports']),
  inventory: generic('Inventory', ['Overview', 'Products', 'Warehouses', 'Reports']),
  accounting: generic('Accounting', ['Overview', 'Accounts', 'Journals', 'Reports']),
};
function generic(title: string, tabs: string[]): ModuleDesign {
  return {
    title,
    tabs,
    metrics: [],
    chart: 'none',
    chartTitle: 'Overview',
    activityTitle: 'Recent records',
    sideTitle: 'Your workspace',
    actions: ['View records', 'Export records', 'Refresh'],
    activity: [],
    alerts: [],
  };
}
export const samples: Record<string, DataRow[]> = {
  Contacts: [
    {
      id: 'AC',
      display_name: 'Sarah Jenkins',
      company: 'Acme Corp',
      email: 'sarah@acme.example',
      status: 'Active',
    },
    {
      id: 'TN',
      display_name: 'Maya Chen',
      company: 'TechNova Inc.',
      email: 'maya@technova.example',
      status: 'Active',
    },
    {
      id: 'GI',
      display_name: 'Alex Vance',
      company: 'Global Industries',
      email: 'alex@global.example',
      status: 'Active',
    },
  ],
  Companies: [
    { id: 'AC', name: 'Acme Corp', industry: 'Technology', status: 'Active' },
    { id: 'TN', name: 'TechNova Inc.', industry: 'Software', status: 'Active' },
    { id: 'GI', name: 'Global Industries', industry: 'Manufacturing', status: 'Active' },
  ],
  'Deals / Pipeline': [
    {
      id: '1',
      title: 'Acme platform rollout',
      stage: 'Proposal',
      value: '$50,000',
      status: 'Open',
    },
    {
      id: '2',
      title: 'TechNova enterprise plan',
      stage: 'Negotiation',
      value: '$32,000',
      status: 'Open',
    },
    {
      id: '3',
      title: 'Global annual renewal',
      stage: 'Qualified',
      value: '$75,000',
      status: 'Won',
    },
  ],
  Tickets: [
    {
      id: '1038',
      ticket_number: '#1038',
      title: 'Server latency in EU region',
      priority: 'Urgent',
      status: 'Open',
      assigned_team_id: null,
    },
    {
      id: '1040',
      ticket_number: '#1040',
      title: 'Hardware replacement request',
      priority: 'High',
      status: 'Open',
      assigned_team_id: null,
    },
    {
      id: '1042',
      ticket_number: '#1042',
      title: 'Password reset for Maya Chen',
      priority: 'Medium',
      status: 'Resolved',
      assigned_team_id: 'Support',
    },
  ],
  'Employee Directory': [
    {
      id: 'SJ',
      name: 'Sarah Jenkins',
      department: 'Sales',
      role: 'Account Executive',
      status: 'Active',
    },
    {
      id: 'MC',
      name: 'Maya Chen',
      department: 'IT',
      role: 'Software Engineer',
      status: 'Onboarding',
    },
    {
      id: 'AV',
      name: 'Alex Vance',
      department: 'Operations',
      role: 'Operations Manager',
      status: 'Active',
    },
  ],
  Campaigns: [
    {
      id: '1',
      name: 'Q4 Promo',
      channel: 'WhatsApp',
      audience: 'Existing customers',
      status: 'Completed',
    },
    {
      id: '2',
      name: 'Welcome Email',
      channel: 'Email',
      audience: 'New customers',
      status: 'Scheduled',
    },
    { id: '3', name: 'Product Update', channel: 'In-App', audience: 'All users', status: 'Draft' },
  ],
  Tasks: [
    { id: '1', title: 'Follow up on Acme proposal', due: 'Today', status: 'Open' },
    { id: '2', title: 'Send TechNova contract', due: 'Tomorrow', status: 'Open' },
  ],
};
