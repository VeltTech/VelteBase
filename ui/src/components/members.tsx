"use client";

import { useState, type FormEvent } from "react";
import { PlusIcon, UserCircleIcon } from "@phosphor-icons/react";
import { CopyButton, Pill, Section, Spinner } from "@/components/bits";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { usePoll } from "@/hooks/use-poll";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, needsRestart, type Role } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ROLES } from "@/lib/vocabulary";

interface Person {
  id: number;
  email: string;
  role: Role;
  second: boolean;
  you: boolean;
  projects: string[];
}
interface Listing {
  members: Person[];
  projects: { ref: string; name: string }[];
}

const FIELD =
  "h-10 w-full rounded-lg border border-input bg-card px-3 text-base outline-none transition-[border-color,box-shadow] duration-150 ease-out focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-60 md:h-9 md:text-sm";

/** A starting password to pass on: 18 letters and digits that cannot be
    mistaken for one another when read aloud or copied by hand. */
function makePassword() {
  const letters = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const picks = crypto.getRandomValues(new Uint32Array(18));
  return Array.from(picks, (n) => letters[n % letters.length]).join("");
}

function failure(error: unknown) {
  if (needsRestart(error))
    return "This Velte console is older than this page. Restart Velte once, then try again.";
  return error instanceof ApiError ? error.message : "That did not go through.";
}

function RoleSelect({
  id,
  value,
  onChange,
}: {
  id: string;
  value: Role;
  onChange: (role: Role) => void;
}) {
  return (
    <select
      id={id}
      value={value}
      className={FIELD}
      onChange={(event) => onChange(event.target.value as Role)}
    >
      {(Object.keys(ROLES) as Role[]).map((role) => (
        <option key={role} value={role}>
          {ROLES[role].label}
        </option>
      ))}
    </select>
  );
}

function YourPassword() {
  return (
    <div className="grid gap-2">
      <Label htmlFor="owner-password">Your password</Label>
      <Input
        id="owner-password"
        name="password"
        type="password"
        required
        autoComplete="current-password"
      />
      <p className="text-xs text-muted-foreground">
        Changes to who can sign in take your own password.
      </p>
    </div>
  );
}

function StartingPassword({ label }: { label: string }) {
  const [value, setValue] = useState(makePassword);
  return (
    <div className="grid gap-2">
      <Label htmlFor="new-password">{label}</Label>
      <div className="flex gap-2">
        <Input
          id="new-password"
          name="newPassword"
          required
          minLength={12}
          maxLength={1024}
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          className="font-mono"
        />
        <Button
          type="button"
          variant="outline"
          onClick={() => setValue(makePassword())}
        >
          New
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Pass this on to them. They can change it in their own Settings.
      </p>
    </div>
  );
}

function Problem({ message }: { message: string }) {
  return message ? (
    <p className="text-sm text-bad" role="alert">
      {message}
    </p>
  ) : null;
}

/** Shown once a person is added, or given a new password, so the owner can
    pass the details on. */
function Handover({
  email,
  password,
  close,
}: {
  email: string;
  password: string;
  close: () => void;
}) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Pass these on</DialogTitle>
        <DialogDescription>
          Give {email} this address and password. They sign in at this
          console&apos;s address and can change the password in Settings.
        </DialogDescription>
      </DialogHeader>
      <dl className="grid gap-3 rounded-lg border bg-muted/40 p-4">
        {[
          ["Email", email, "email address"],
          ["Password", password, "password"],
        ].map(([label, value, what]) => (
          <div key={label} className="flex items-center gap-3">
            <dt className="w-20 shrink-0 text-muted-foreground">{label}</dt>
            <dd className="min-w-0 flex-1 truncate font-mono">{value}</dd>
            <CopyButton value={value} what={what} />
          </div>
        ))}
      </dl>
      <DialogFooter>
        <Button onClick={close}>Done</Button>
      </DialogFooter>
    </>
  );
}

function AddMember({
  done,
  close,
}: {
  /** Reload the list once a change is made. */
  done: () => Promise<void>;
  close: () => void;
}) {
  const [role, setRole] = useState<Role>("developer");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [added, setAdded] = useState<{ email: string; password: string }>();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setMessage("");
    try {
      await api<Listing>("members", {
        post: {
          email: data.get("email"),
          role,
          newPassword: data.get("newPassword"),
          password: data.get("password"),
        },
      });
      await done();
      setAdded({
        email: String(data.get("email")).trim().toLowerCase(),
        password: String(data.get("newPassword")),
      });
    } catch (error) {
      setMessage(failure(error));
    } finally {
      setBusy(false);
    }
  }
  if (added) return <Handover {...added} close={close} />;
  return (
    <form className="grid gap-5" onSubmit={submit}>
      <DialogHeader>
        <DialogTitle>Add a member</DialogTitle>
        <DialogDescription>
          They sign in with their email address and the password you give them.
        </DialogDescription>
      </DialogHeader>
      <div className="grid gap-2">
        <Label htmlFor="member-email">Email address</Label>
        <Input
          id="member-email"
          name="email"
          type="email"
          required
          autoFocus
          maxLength={254}
          autoComplete="off"
        />
      </div>
      <div className="grid gap-2">
        <Label htmlFor="member-role">Role</Label>
        <RoleSelect id="member-role" value={role} onChange={setRole} />
        <p className="text-xs text-muted-foreground">{ROLES[role].can}</p>
      </div>
      <StartingPassword label="Starting password" />
      <YourPassword />
      <Problem message={message} />
      <DialogFooter>
        <Button type="button" variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          {busy ? <Spinner /> : null}
          Add member
        </Button>
      </DialogFooter>
    </form>
  );
}

type Step = "edit" | "password" | "second" | "remove";

function EditMember({
  person,
  listing,
  done,
  close,
}: {
  person: Person;
  listing: Listing;
  /** Reload the list once a change is made. */
  done: () => Promise<void>;
  close: () => void;
}) {
  const notify = useToast();
  const [step, setStep] = useState<Step>("edit");
  const [role, setRole] = useState<Role>(person.role);
  const [busy, setBusy] = useState(false);
  // A tick shows at once; it goes back only if saving it fails.
  const [wanted, setWanted] = useState<Record<string, boolean>>({});
  const [message, setMessage] = useState("");
  const [handover, setHandover] = useState<string>();

  async function confirmed(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = data.get("password");
    const path = `members/${person.id}/`;
    setBusy(true);
    setMessage("");
    try {
      if (step === "edit") {
        await api<Listing>(path + "role", { post: { role, password } });
        await done();
        notify(`${person.email} is now ${ROLES[role].label.toLowerCase()}.`);
        close();
      } else if (step === "password") {
        const newPassword = String(data.get("newPassword"));
        await api<Listing>(path + "password", {
          post: { newPassword, password },
        });
        await done();
        setHandover(newPassword);
      } else if (step === "second") {
        await api<Listing>(path + "second-off", { post: { password } });
        await done();
        notify(
          `The authenticator step is off for ${person.email}. They sign in with the password.`,
        );
        close();
      } else {
        await api<Listing>(path + "remove", { post: { password } });
        await done();
        notify(`${person.email} can no longer sign in.`);
        close();
      }
    } catch (error) {
      setMessage(failure(error));
    } finally {
      setBusy(false);
    }
  }

  async function access(ref: string, allowed: boolean) {
    setWanted((now) => ({ ...now, [ref]: allowed }));
    setMessage("");
    try {
      await api<Listing>(`members/${person.id}/access`, {
        post: { ref, allowed },
      });
      await done();
    } catch (error) {
      setMessage(failure(error));
    } finally {
      setWanted((now) => {
        const rest = { ...now };
        delete rest[ref];
        return rest;
      });
    }
  }

  if (handover)
    return <Handover email={person.email} password={handover} close={close} />;

  const back = (
    <Button
      type="button"
      variant="outline"
      onClick={() => {
        setStep("edit");
        setMessage("");
      }}
    >
      Back
    </Button>
  );

  if (step !== "edit") {
    const words = {
      password: {
        title: "Give a new password",
        about:
          "Their current password stops working, and every browser they are signed in on is signed out.",
        action: "Set password",
      },
      second: {
        title: "Turn off their authenticator step",
        about:
          "For someone who lost their phone and their recovery codes. They sign in with the password alone, and set the step up again where Velte requires it.",
        action: "Turn off",
      },
      remove: {
        title: "Remove from the workspace",
        about:
          "They can no longer sign in, and are signed out at once. Projects they made stay, under your name.",
        action: "Remove member",
      },
    }[step];
    return (
      <form className="grid gap-5" onSubmit={confirmed}>
        <DialogHeader>
          <DialogTitle>{words.title}</DialogTitle>
          <DialogDescription>
            {person.email}. {words.about}
          </DialogDescription>
        </DialogHeader>
        {step === "password" ? <StartingPassword label="New password" /> : null}
        <YourPassword />
        <Problem message={message} />
        <DialogFooter>
          {back}
          <Button
            type="submit"
            disabled={busy}
            variant={step === "remove" ? "destructive" : "default"}
          >
            {busy ? <Spinner /> : null}
            {words.action}
          </Button>
        </DialogFooter>
      </form>
    );
  }

  const changed = role !== person.role;
  return (
    <form className="grid gap-5" onSubmit={confirmed}>
      <DialogHeader>
        <DialogTitle className="truncate">{person.email}</DialogTitle>
        <DialogDescription>
          {ROLES[person.role].label}
          {person.second ? ". Signs in with an authenticator app." : "."}
        </DialogDescription>
      </DialogHeader>
      <div className="grid gap-2">
        <Label htmlFor="edit-role">Role</Label>
        <RoleSelect id="edit-role" value={role} onChange={setRole} />
        <p className="text-xs text-muted-foreground">{ROLES[role].can}</p>
      </div>
      {changed ? <YourPassword /> : null}

      <fieldset className="grid gap-2">
        <legend className="mb-2 text-sm font-medium">Projects</legend>
        {person.role === "owner" ? (
          <p className="text-sm text-muted-foreground">
            Owners see every project.
          </p>
        ) : !listing.projects.length ? (
          <p className="text-sm text-muted-foreground">
            This workspace has no projects yet.
          </p>
        ) : (
          <>
            <ul className="max-h-52 divide-y overflow-y-auto rounded-lg border">
              {listing.projects.map((project) => {
                const saving = project.ref in wanted;
                const on = saving
                  ? wanted[project.ref]
                  : person.projects.includes(project.ref);
                return (
                  <li key={project.ref}>
                    <label className="flex cursor-pointer items-center gap-3 px-3 py-2.5 text-sm hover:bg-muted/60">
                      <input
                        type="checkbox"
                        checked={on}
                        disabled={saving}
                        className="size-4 accent-[var(--primary)]"
                        onChange={() => void access(project.ref, !on)}
                      />
                      <span className="min-w-0 flex-1 truncate">
                        {project.name}
                      </span>
                      {saving ? <Spinner /> : null}
                    </label>
                  </li>
                );
              })}
            </ul>
            <p className="text-xs text-muted-foreground">
              Saved as you tick. Branches come with their project. Projects they
              made themselves are always theirs.
            </p>
          </>
        )}
      </fieldset>

      <Problem message={message} />

      <div className="grid gap-1 border-t pt-4">
        {(
          [
            ["password", "Give a new password…"],
            ...(person.second
              ? [["second", "Turn off their authenticator step…"]]
              : []),
            ["remove", "Remove from the workspace…"],
          ] as [Step, string][]
        ).map(([to, label]) => (
          <button
            key={to}
            type="button"
            onClick={() => {
              setStep(to);
              setMessage("");
            }}
            className={cn(
              "rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:bg-muted",
              to === "remove" && "text-bad",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <DialogFooter>
        <Button type="button" variant="outline" onClick={close}>
          {changed ? "Cancel" : "Done"}
        </Button>
        {changed ? (
          <Button type="submit" disabled={busy}>
            {busy ? <Spinner /> : null}
            Save role
          </Button>
        ) : null}
      </DialogFooter>
    </form>
  );
}

function summary(person: Person, total: number) {
  if (person.role === "owner") return "Sees every project";
  const n = person.projects.length;
  if (!n) return "Only projects they make";
  if (n === total && total > 1) return "Given every project";
  return `Given ${n} ${n === 1 ? "project" : "projects"}`;
}

/** Settings: who can sign in to the workspace, as what, and to which
    projects. Owners manage it; everyone else is told whom to ask. */
export function Members({ org }: { org: string }) {
  const { member } = useSession();
  const owner = member.role === "owner";
  const [open, setOpen] = useState<"add" | number | null>(null);
  const polled = usePoll<Listing>(
    owner ? "members" : null,
    () => api<Listing>("members"),
    30000,
  );
  const listing = polled.data ?? undefined;
  const problem = polled.error && !listing ? failure(polled.error) : "";

  if (!owner)
    return (
      <Section
        id="people"
        title="Members"
        about={`The owners of ${org} add people, choose their roles and decide which projects they see. Ask one of them.`}
      >
        <p className="text-sm text-muted-foreground">
          You see the projects you made and the ones an owner gave you.
        </p>
      </Section>
    );

  const editing =
    typeof open === "number"
      ? listing?.members.find((p) => p.id === open)
      : undefined;

  return (
    <Section
      id="people"
      title="Members"
      about={`People who can sign in to ${org}. Owners see every project; developers and viewers see the projects they make and the ones you give them.`}
      action={
        <Button onClick={() => setOpen("add")} disabled={!listing}>
          <PlusIcon aria-hidden weight="bold" />
          Add member
        </Button>
      }
    >
      {problem ? (
        <p className="text-sm text-bad" role="alert">
          {problem}
        </p>
      ) : !listing ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner /> Loading members…
        </p>
      ) : (
        <ul aria-label="Members" className="-my-3 divide-y">
          {listing.members.map((person) => (
            <li key={person.id} className="flex items-center gap-3 py-3">
              <UserCircleIcon
                aria-hidden
                size={28}
                className="shrink-0 text-muted-foreground"
              />
              <div className="min-w-0 flex-1">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="truncate text-sm font-medium">
                    {person.email}
                  </span>
                  {person.you ? <Pill tone="ok">You</Pill> : null}
                </div>
                <p className="truncate text-xs text-muted-foreground">
                  {ROLES[person.role].label} ·{" "}
                  {summary(person, listing.projects.length)}
                  {person.second ? " · Authenticator on" : ""}
                </p>
              </div>
              {person.you ? null : (
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={`Edit ${person.email}`}
                  onClick={() => setOpen(person.id)}
                >
                  Edit
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={open !== null}
        onOpenChange={(value) => {
          if (!value) setOpen(null);
        }}
      >
        <DialogContent>
          {open === "add" ? (
            <AddMember done={polled.refresh} close={() => setOpen(null)} />
          ) : editing && listing ? (
            <EditMember
              key={editing.id}
              person={editing}
              listing={listing}
              done={polled.refresh}
              close={() => setOpen(null)}
            />
          ) : null}
        </DialogContent>
      </Dialog>
    </Section>
  );
}
