Deno.serve(async (request) => {
  const authorization = request.headers.get("Authorization");
  if (!authorization) return new Response("Sign in required", { status: 401 });
  const response = await fetch(Deno.env.get("SUPABASE_URL") + "/auth/v1/user", {
    headers: {
      Authorization: authorization,
      apikey: Deno.env.get("SUPABASE_ANON_KEY")!,
    },
  });
  if (!response.ok) return new Response("Sign in required", { status: 401 });
  const user = await response.json();
  return Response.json({ status: "ok", user_id: user.id });
});
