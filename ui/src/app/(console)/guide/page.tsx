import type { Metadata } from "next";
import { GuideScreen } from "@/components/screens/guide-screen";

export const metadata: Metadata = { title: "Guide" };

export default function GuidePage() {
  return <GuideScreen />;
}
