import { Shield } from 'lucide-react';
import Card from '../common/Card';

export default function AuthLayout({ children }) {
  return (
    <div className="dark min-h-screen bg-slate-950 px-4 py-10 text-slate-100">
      <div className="mx-auto flex min-h-[calc(100vh-5rem)] max-w-md flex-col justify-center">
        <div className="mb-8 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-md bg-blue-600">
            <Shield className="h-6 w-6 text-white" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold text-white">SecureOps</h1>
            <p className="text-sm text-slate-400">SOC Analyst Workbench</p>
          </div>
        </div>
        <Card>{children}</Card>
      </div>
    </div>
  );
}
