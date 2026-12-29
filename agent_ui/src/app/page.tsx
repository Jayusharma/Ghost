import { LoginButton } from "@/features/auth/LoginButton";

export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6">
      <h1 className="text-2xl font-semibold">Agent</h1>
      <LoginButton />
    </main>
  );
}
