import type { Metadata } from "next";
import { AgentSignIn } from "@/components/agent-signin";

export const metadata: Metadata = { title: "Allow an agent" };

export default function AuthorizePage() {
  return <AgentSignIn />;
}
