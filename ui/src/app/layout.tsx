import type { Metadata, Viewport } from "next";
import { CSPProvider } from "@base-ui/react/csp-provider";
import { CatchInstallOffer } from "@/components/install-app";
import { ToastProvider } from "@/components/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";
import "./project.css";
import "./console.css";
import "./authentication.css";
import "./log-details.css";
import "./sign-in.css";

export const metadata: Metadata = {
  title: { default: "Velte console", template: "%s · Velte console" },
  description:
    "Create and run private backend projects on this computer, and see exactly what each one is doing.",
  // Installed on a phone's home screen, the console keeps the Velte mark.
  icons: { apple: "/icons/velte-180.png" },
  appleWebApp: { title: "Velte", statusBarStyle: "default" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f7f8" },
    { media: "(prefers-color-scheme: dark)", color: "#0c141b" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full flex-col">
        <CatchInstallOffer />
        {/* The server's Content-Security-Policy forbids inline styles, so
            Base UI must not inject its own <style> elements. */}
        <CSPProvider disableStyleElements>
          <TooltipProvider delay={300}>
            <ToastProvider>{children}</ToastProvider>
          </TooltipProvider>
        </CSPProvider>
      </body>
    </html>
  );
}
