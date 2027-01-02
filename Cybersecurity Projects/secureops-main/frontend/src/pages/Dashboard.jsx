import { Activity, AlertTriangle, Clock, ShieldCheck, TicketCheck } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import AlertTrendChart from '../components/dashboard/AlertTrendChart';
import AnalyticsPanel from '../components/dashboard/AnalyticsPanel';
import RecentAlerts from '../components/dashboard/RecentAlerts';
import SeverityPieChart from '../components/dashboard/SeverityPieChart';
import StatsCard from '../components/dashboard/StatsCard';
import TopThreatsWidget from '../components/dashboard/TopThreatsWidget';
import LoadError from '../components/common/LoadError';
import Loading from '../components/common/Loading';
import { reportService } from '../services/reportService';
import { duration, numberCompact, percent } from '../utils/formatters';

export default function Dashboard() {
  const stats = useQuery({ queryKey: ['dashboard', 'stats'], queryFn: reportService.dashboardStats });
  const trend = useQuery({ queryKey: ['dashboard', 'trend'], queryFn: () => reportService.alertsTrend(14) });
  const recent = useQuery({ queryKey: ['dashboard', 'recent'], queryFn: reportService.recentAlerts });
  const threats = useQuery({ queryKey: ['dashboard', 'threats'], queryFn: reportService.topThreats });
  const deep = useQuery({ queryKey: ['dashboard', 'deep'], queryFn: reportService.deepAnalytics });

  if (stats.isLoading) return <Loading label="Loading dashboard" />;
  const data = stats.data || {};
  const alertData = data.alerts || {};
  const caseData = data.cases || {};

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-semibold text-slate-950 dark:text-white">Dashboard</h1>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Live operational posture across alerts, cases, and response performance.</p>
      </div>
      {stats.isError ? <LoadError what="the dashboard figures" /> : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <StatsCard title="Alerts 24h" value={numberCompact(alertData.total_24h)} detail={`${numberCompact(alertData.total_7d)} in 7 days`} icon={AlertTriangle} tone="text-orange-600 dark:text-orange-300" />
        <StatsCard title="Open cases" value={numberCompact(caseData.open)} detail={`${numberCompact(caseData.closed)} closed`} icon={TicketCheck} tone="text-indigo-600 dark:text-indigo-300" />
        <StatsCard title="MTTR" value={duration(data.mttr_minutes)} detail="Mean time to resolve an alert" icon={Clock} />
        <StatsCard title="SLA compliance" value={percent(data.sla_compliance_rate)} detail={`${caseData.sla_breached || 0} breached`} icon={ShieldCheck} tone="text-green-600 dark:text-green-300" />
        <StatsCard title="Conversion" value={percent(data.alert_to_case_conversion_rate)} detail="Alerts to cases" icon={Activity} tone="text-cyan-600 dark:text-cyan-300" />
      </div>}
      <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        {trend.isError ? <LoadError what="the alert trend" /> : <AlertTrendChart data={trend.data || []} />}
        {stats.isError ? null : <SeverityPieChart data={alertData.severity_breakdown || {}} />}
      </div>
      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        {recent.isError ? <LoadError what="recent alerts" /> : <RecentAlerts alerts={recent.data || []} />}
        {threats.isError ? <LoadError what="threat categories" /> : <TopThreatsWidget data={threats.data || []} />}
      </div>
      {deep.isError ? <LoadError what="analytics" /> : deep.data ? <AnalyticsPanel data={deep.data} /> : null}
    </div>
  );
}
