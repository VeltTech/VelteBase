import type { ReactNode } from "react";

export function AuthSection({
  title, id, about, action, children, flush = false,
}: {
  title: string;
  id: string;
  about?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  flush?: boolean;
}) {
  return (
    <section className="auth-section" id={id} aria-labelledby={id + "-title"}>
      <div className="auth-section-heading">
        <div className="min-w-0">
          <h2 id={id + "-title"}>{title}</h2>
          {about && <p>{about}</p>}
        </div>
        {action}
      </div>
      <div className={flush ? "auth-card" : "auth-card auth-padded"}>{children}</div>
    </section>
  );
}
