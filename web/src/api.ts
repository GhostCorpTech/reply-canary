export async function request(
  path: string,
  token: string,
  extra: RequestInit = {},
) {
  const res = await fetch("/api/" + path, {
    ...extra,
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    headers: { ...extra.headers, Authorization: "Bearer " + token },
  });
  if (!res.ok)
    throw Error((await res.json().catch(() => ({}))).error || "server_busy");
  return res;
}
