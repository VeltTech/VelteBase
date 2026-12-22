// What to try when a project stops. Text between backticks is shown as code.

export function advice(reason: string, ref: string): string[] {
  void ref;
  const inspect =
    "The Services list on this page marks any service that is not healthy. Open Logs in the project menu to read that service's recent lines.";
  const rules: [RegExp, string[]][] = [
    [
      /Docker engine unavailable/i,
      [
        "Start Docker Desktop and wait until it reports that the engine is running.",
        "Run Velte from the same Windows account that can run `docker info` successfully.",
      ],
    ],
    [
      /Docker context/i,
      [
        "Switch Docker to a context on this computer, such as `default` or `desktop-linux`. This pilot does not use remote engines.",
      ],
    ],
    [
      /fetch the pinned|distribution|(Supabase|project) template/i,
      [
        "Check this computer's internet connection. The template is downloaded from GitHub, and Git must be installed.",
        "To download it ahead of time, run `python manage.py prepare` in the Velte folder.",
      ],
    ],
    [
      /rejected the project configuration/i,
      [
        "Update Docker Desktop so that Docker Compose v2 is available, then retry.",
      ],
    ],
    [
      /port range is exhausted/i,
      [
        "This computer has no project ports left in Velte's range. Ask the workspace owner to remove projects that are no longer needed.",
      ],
    ],
    [
      /services did not start/i,
      [
        "The reason above names the service that did not become healthy. Velte already tried three times.",
        inspect,
        "If another program is using this project's ports, close it or free the port.",
        "The first start downloads several large images. On a slow connection, a retry often finishes the job.",
      ],
    ],
    [
      /migration failed/i,
      [
        "Open Logs in the project menu and choose the database service to read its own error.",
      ],
    ],
    [/Studio|gateway/i, [inspect]],
    [
      /isolation check failed/i,
      [
        "Open both pilot projects and make sure each one passed its own service checks.",
        "Run `python manage.py check` in the Velte folder to repeat the check and read its output.",
      ],
    ],
    [
      /(SDK|client library) is not installed/i,
      [
        "Run `npm ci --ignore-scripts` in the Velte folder so the client library is installed, and confirm `node --version` reports 22 or newer.",
      ],
    ],
    [
      /SDK check failed/i,
      [
        "The reason above names the check that failed.",
        "Retry. Services sometimes need a minute to settle after their first start, and a retry runs every check again.",
        inspect,
      ],
    ],
    [
      /could not stop|did not report/i,
      ["Make sure Docker Desktop is running, then retry."],
    ],
    [
      /interrupted/i,
      [
        "Make sure Docker Desktop is running and the Velte window stayed open, then retry.",
      ],
    ],
  ];
  return rules.find(([pattern]) => pattern.test(reason))?.[1] ?? [inspect];
}
