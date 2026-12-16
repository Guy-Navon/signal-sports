import React, { lazy } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { AppProvider } from '@/context/AppContext';
import { AuthProvider } from '@/context/AuthContext';
import AppShell from '@/components/shell/AppShell';
import RequireSession from '@/components/shell/RequireSession';
import RequireOpsRole from '@/components/shell/RequireOpsRole';
import LazyBoundary from '@/components/shell/LazyBoundary';
import Feed from '@/pages/Feed';
import Preferences from '@/pages/Preferences';
import LegacyPreferencesRedirect from '@/components/preferences/LegacyPreferencesRedirect';
import Results from '@/pages/Results';
import Account from '@/pages/Account';
import Login from '@/pages/Login';
import Onboarding from '@/pages/Onboarding';
import PendingApproval from '@/pages/PendingApproval';
import Signup from '@/pages/Signup';
import Privacy from '@/pages/Privacy';
import VerifyEmail from '@/pages/VerifyEmail';
import ForgotPassword from '@/pages/ForgotPassword';
import ResetPassword from '@/pages/ResetPassword';
import PageNotFound from '@/lib/PageNotFound';
import { queryClientInstance } from '@/lib/query-client';
import './index.css';

// Screens most sessions never open load on demand (#199). The ops console is
// admin-only under a consumer session; calibration is an occasional tool.
const Sources = lazy(() => import('@/pages/Sources'));
const Debug = lazy(() => import('@/pages/Debug'));
const LlmQa = lazy(() => import('@/pages/LlmQa'));
const Signups = lazy(() => import('@/pages/Signups'));
const Users = lazy(() => import('@/pages/Users'));
const Analytics = lazy(() => import('@/pages/Analytics'));

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClientInstance}>
      <BrowserRouter>
        <AuthProvider>
          {/* AppProvider consumes AuthContext for the consumer/QA data split
              (User Platform PR 5, #53) — it must sit below AuthProvider. */}
          <AppProvider>
            <Routes>
              {/* Auth pages: product-styled routes OUTSIDE both AppShell groups
                  (PageNotFound precedent). Redirect away in local/bypass modes. */}
              <Route path="login" element={<Login />} />
              <Route path="signup" element={<Signup />} />
              <Route path="privacy" element={<Privacy />} />
              <Route path="verify-email" element={<VerifyEmail />} />
              <Route path="forgot-password" element={<ForgotPassword />} />
              <Route path="reset-password" element={<ResetPassword />} />

              {/* Session guard: pass-through in local/bypass; login-gate under
                  enforcement (User Platform PR 3). */}
              <Route element={<RequireSession />}>
                {/* Welcome (PR 4, #52): a full-canvas product moment outside
                    the shells, inside the session guard. */}
                <Route path="welcome" element={<Onboarding />} />
                <Route path="pending" element={<PendingApproval />} />
                <Route element={<AppShell area="product" />}>
                  <Route index element={<Feed />} />
                  <Route path="preferences/:tab?" element={<Preferences />} />
                  <Route path="interests" element={<LegacyPreferencesRedirect />} />
                  <Route path="calibration" element={<LegacyPreferencesRedirect />} />
                  <Route path="results" element={<Results />} />
                  <Route path="account" element={<Account />} />
                </Route>
                {/* Ops console: admin-only under a consumer session (#54);
                    local/bypass keep today's open console. */}
                <Route element={<RequireOpsRole />}>
                  <Route element={<AppShell area="ops" />}>
                    <Route path="sources" element={<LazyBoundary><Sources /></LazyBoundary>} />
                    <Route path="debug" element={<LazyBoundary><Debug /></LazyBoundary>} />
                    <Route path="llm-qa" element={<LazyBoundary><LlmQa /></LazyBoundary>} />
                    <Route path="signups" element={<LazyBoundary><Signups /></LazyBoundary>} />
                    <Route path="users" element={<LazyBoundary><Users /></LazyBoundary>} />
                    <Route path="analytics" element={<LazyBoundary><Analytics /></LazyBoundary>} />
                  </Route>
                </Route>
              </Route>
              <Route path="*" element={<PageNotFound />} />
            </Routes>
          </AppProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>
);
