import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import toast from 'react-hot-toast';
import { useNavigate } from 'react-router-dom';
import Button from '../components/common/Button';
import Input from '../components/common/Input';
import AuthLayout from '../components/layout/AuthLayout';
import { useAuth } from '../hooks/useAuth';
import { authService } from '../services/authService';
import { useAuthStore } from '../store/authStore';

function errorMessage(error) {
  if (!error.response) return 'Cannot reach SecureOps API. Check that the backend is running on port 8000.';
  const detail = error.response.data?.detail;
  return typeof detail === 'string' ? detail : 'Could not change the password';
}

export default function ChangePassword() {
  const navigate = useNavigate();
  const { logout } = useAuth();
  const setSession = useAuthStore((state) => state.setSession);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const change = useMutation({
    mutationFn: () => authService.changePassword(current, next),
    onSuccess: (data) => {
      setSession(data);
      toast.success('Password changed');
      navigate('/', { replace: true });
    },
    onError: (error) => toast.error(errorMessage(error))
  });

  return (
    <AuthLayout>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (next !== repeat) {
            toast.error('The new passwords do not match');
            return;
          }
          change.mutate();
        }}
      >
        <div>
          <h2 className="text-lg font-semibold text-white">Choose your password</h2>
          <p className="mt-1 text-sm text-slate-400">Use at least 8 characters.</p>
        </div>
        <Input label="Current password" type="password" value={current} onChange={(event) => setCurrent(event.target.value)} autoComplete="current-password" required />
        <Input label="New password" type="password" value={next} onChange={(event) => setNext(event.target.value)} autoComplete="new-password" minLength={8} required />
        <Input label="Repeat new password" type="password" value={repeat} onChange={(event) => setRepeat(event.target.value)} autoComplete="new-password" minLength={8} required />
        <Button className="w-full" type="submit" isLoading={change.isPending}>
          Save password
        </Button>
        <Button className="w-full" type="button" variant="ghost" onClick={() => logout.mutate()}>
          Sign out
        </Button>
      </form>
    </AuthLayout>
  );
}
