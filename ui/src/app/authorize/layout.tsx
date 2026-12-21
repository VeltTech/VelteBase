import { Suspense, type ReactNode } from "react";
import { SessionProvider } from "@/components/session";

// An agent sends its person here to sign in and say yes. Sign-in comes
// first; the console's navigation does not, as this is a single question.
export default function AuthorizeLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <Suspense fallback={null}>{children}</Suspense>
    </SessionProvider>
  );
}
