import { AuthExperience } from "@/components/auth/auth-experience";

// Native allauth emails use a combined UUID-hex/token key; REST emails use
// the separate [uid]/[token] route alongside this fallback.
export default async function PasswordResetKeyPage({
  params,
}: {
  params: Promise<{ uid: string }>;
}) {
  const { uid: key } = await params;
  const separator = key.indexOf("-");
  return (
    <AuthExperience
      initialMode="reset"
      uid={separator > 0 ? key.slice(0, separator) : ""}
      token={separator > 0 ? key.slice(separator + 1) : ""}
    />
  );
}
