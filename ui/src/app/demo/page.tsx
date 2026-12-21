import { Suspense } from "react";
import type { Metadata } from "next";
import { SampleApp } from "@/components/screens/sample-app";

export const metadata: Metadata = { title: "Sample app" };

export default function SampleAppPage() {
  return (
    <Suspense fallback={null}>
      <SampleApp />
    </Suspense>
  );
}
