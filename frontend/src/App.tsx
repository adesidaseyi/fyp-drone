import { BrowserRouter, Route, Routes } from "react-router";
import { MockFeedDebugView } from "./debug/MockFeedDebugView";
import { AuthProvider } from "./context/AuthProvider";
import { TelemetrySocketProvider } from "./context/TelemetrySocketProvider";
import { RequireAuth } from "./components/RequireAuth";
import { DashboardLayout } from "./layout/DashboardLayout";
import { CommandView } from "./views/CommandView";
import { ObserverView } from "./views/ObserverView";
import { LoginView } from "./views/LoginView";

function App() {
  return (
    <AuthProvider>
      <TelemetrySocketProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginView />} />
            <Route
              path="/debug"
              element={
                <RequireAuth>
                  <MockFeedDebugView />
                </RequireAuth>
              }
            />
            <Route
              path="/"
              element={
                <RequireAuth role="pilot">
                  <DashboardLayout>
                    <CommandView />
                  </DashboardLayout>
                </RequireAuth>
              }
            />
            <Route
              path="/observer"
              element={
                <RequireAuth>
                  <DashboardLayout>
                    <ObserverView />
                  </DashboardLayout>
                </RequireAuth>
              }
            />
          </Routes>
        </BrowserRouter>
      </TelemetrySocketProvider>
    </AuthProvider>
  );
}

export default App;
