import type { Metadata } from "next";
import Link from "next/link";
import { Mark } from "@/components/mark";
import { buttonVariants } from "@/components/ui/button";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center px-6 py-16">
      <Mark className="size-10 text-lg" />
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">
        There is no page at this address
      </h1>
      <p className="mt-2 text-[0.9375rem] text-muted-foreground">
        The link may be old or mistyped. Your projects and the guide are one
        click away.
      </p>
      <div className="mt-7 flex flex-wrap gap-2">
        <Link href="/" className={buttonVariants()}>
          Go to projects
        </Link>
        <Link href="/guide" className={buttonVariants({ variant: "outline" })}>
          Read the guide
        </Link>
      </div>
    </main>
  );
}
