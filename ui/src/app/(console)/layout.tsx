import { Suspense, type ReactNode } from "react";
import { ProjectDataProvider } from "@/components/project/project-data";
import { SessionProvider } from "@/components/session";
import { Shell } from "@/components/shell";

// Every console page sits behind sign-in and shares the same navigation.
// The navigation reads the address (?ref=...), which is only known in the
// browser, hence the Suspense boundary.
export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <Suspense fallback={null}>
        <ProjectDataProvider>
          <Shell>{children}</Shell>
        </ProjectDataProvider>
      </Suspense>
    </SessionProvider>
  );
}
