"use client";

import {
  createContext,
  use,
  useCallback,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useRouter } from "next/navigation";
import { Notice, Spinner } from "@/components/bits";
import { Mark } from "@/components/mark";
import { Enroll, SignIn } from "@/components/sign-in";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import {
  api,
  ApiError,
  setCsrf,
  SETUP_NEEDED,
  SIGNED_OUT,
  type Member,
} from "@/lib/api";

type State =
  | { status: "loading" }
  | { status: "out" }
  | { status: "down"; message: string }
  // The password is kept only to carry it from the sign-in screen to the
  // authenticator setup that follows it, so it is not asked for twice.
  | { status: "in"; member: Member; password?: string };

interface Session {
  member: Member;
  signOut: () => Promise<void>;
  /** Read the account again, after something about it changed. A password
      typed a moment ago can be passed on to the setup that may follow. */
  refresh: (password?: string) => Promise<void>;
}

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = use(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider above it");
  return session;
}

/** Shows the console to signed-in members and the sign-in screen to others. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const router = useRouter();
  const notify = useToast();

  const load = useCallback(async (password?: unknown) => {
    try {
      const member = await api<Member>("session");
      setCsrf(member.csrf);
      setState({
        status: "in",
        member,
        password: typeof password === "string" ? password : undefined,
      });
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401)
        setState({ status: "out" });
      else
        setState({
          status: "down",
          message:
            caught instanceof ApiError
              ? caught.message
              : "Velte is not answering.",
        });
    }
  }, []);

  useEffect(() => {
    // State is set when the request answers, not during the effect itself.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
    const onSignedOut = () => {
      setCsrf("");
      setState({ status: "out" });
    };
    const onSetupNeeded = () => void load();
    window.addEventListener(SIGNED_OUT, onSignedOut);
    window.addEventListener(SETUP_NEEDED, onSetupNeeded);
    return () => {
      window.removeEventListener(SIGNED_OUT, onSignedOut);
      window.removeEventListener(SETUP_NEEDED, onSetupNeeded);
    };
  }, [load]);

  const signOut = useCallback(async () => {
    try {
      await api("logout", { post: {} });
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        notify(
          "Could not confirm sign-out. Restore the connection and try again.",
          "bad",
        );
        return;
      }
    }
    setCsrf("");
    setState({ status: "out" });
    // Leave the address clean, so the next person starts at the projects page.
    router.replace("/");
    notify("Signed out");
  }, [notify, router]);

  if (state.status === "loading")
    return (
      <div
        role="status"
        className="flex min-h-dvh flex-col items-center justify-center gap-4 text-sm text-muted-foreground"
      >
        <Mark className="size-10 text-lg" />
        <span className="flex items-center gap-2">
          <Spinner /> Opening the console…
        </span>
      </div>
    );

  if (state.status === "down")
    return (
      <div className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center gap-5 px-4">
        <Mark className="size-10 text-lg" />
        <Notice
          title="The console cannot reach Velte"
          action={
            <Button variant="outline" size="sm" onClick={load}>
              Try again
            </Button>
          }
        >
          {state.message}
        </Notice>
      </div>
    );

  if (state.status === "out") return <SignIn onSignedIn={load} />;

  // Where the workspace requires the authenticator app, nothing else opens
  // until this member has set theirs up.
  if (state.member.secondRequired && !state.member.second)
    return (
      <Enroll
        email={state.member.email}
        password={state.password}
        onDone={() => load()}
        signOut={signOut}
      />
    );

  return (
    <SessionContext value={{ member: state.member, signOut, refresh: load }}>
      {children}
    </SessionContext>
  );
}
