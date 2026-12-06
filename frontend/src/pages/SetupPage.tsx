import { FormEvent, useState } from "react";
import { Lock, Sparkles } from "lucide-react";
import { setupAdminPassword } from "../api";
import { getStrings, Lang } from "../i18n";

interface SetupPageProps {
  lang: Lang;
  onSuccess: () => void;
  onNavigate: (path: string) => void;
}

export function SetupPage({ lang, onSuccess, onNavigate }: SetupPageProps) {
  const t = getStrings(lang);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if (password.length < 4) {
      setError(t.passwordMinError);
      return;
    }
    if (password !== confirm) {
      setError(t.passwordMismatchError);
      return;
    }
    setLoading(true);
    try {
      await setupAdminPassword(password);
      onSuccess();
      onNavigate("/admin");
    } catch (err) {
      setError(err instanceof Error ? err.message : t.setupError);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-gradient-to-b from-zinc-950 via-zinc-900 to-zinc-950">
      <div className="w-full max-w-md rounded-3xl border border-white/10 bg-white/5 backdrop-blur-xl p-6 sm:p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-fuchsia-500 to-violet-600 flex items-center justify-center shadow-lg shadow-fuchsia-500/20">
            <Sparkles className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">{t.firstRunTitle}</h1>
            <p className="text-sm text-zinc-400">{t.firstRunSubtitle}</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-zinc-400 mb-1.5">
              {t.adminPasswordLabel}
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t.passwordMinPlaceholder}
                className="w-full rounded-2xl bg-zinc-900/80 border border-white/10 pl-10 pr-4 py-3 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500 transition"
                autoFocus
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-zinc-400 mb-1.5">
              {t.confirmPasswordLabel}
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                placeholder={t.confirmPasswordPlaceholder}
                className="w-full rounded-2xl bg-zinc-900/80 border border-white/10 pl-10 pr-4 py-3 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500 transition"
              />
            </div>
          </div>

          {error && (
            <div className="rounded-2xl bg-rose-500/15 border border-rose-500/30 px-4 py-2.5 text-sm text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-2xl bg-gradient-to-r from-fuchsia-500 to-violet-600 py-3 font-semibold text-white shadow-lg shadow-fuchsia-500/25 hover:opacity-95 active:scale-[0.99] transition disabled:opacity-50"
          >
            {loading ? t.saving : t.saveAndLogin}
          </button>
        </form>
      </div>
    </div>
  );
}
