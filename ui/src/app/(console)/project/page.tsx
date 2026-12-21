import { Suspense } from "react";
import type { Metadata } from "next";
import { ProjectView } from "@/components/project/project-view";

export const metadata: Metadata = { title: "Project" };

// The project is named in the address (?ref=...), which is only known in the
// browser, so the view reads it inside a Suspense boundary.
export default function ProjectPage() {
  return (
    <Suspense fallback={null}>
      <ProjectView />
    </Suspense>
  );
}
