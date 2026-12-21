import type { MetadataRoute } from "next";

// The console is a static export, so the manifest is written once at build.
export const dynamic = "force-static";

/** Lets the browser install the console as an app of its own window. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Velte console",
    short_name: "Velte",
    description:
      "Create and run private backend projects on this computer, and see exactly what each one is doing.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#f4f7f8",
    theme_color: "#f4f7f8",
    icons: [
      {
        src: "/icons/velte-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/velte-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/velte-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
