import { call } from "./api";

type Provider = { id: string; name: string };

/** Writing new parts is only offered on a computer that has Claude Code. */
class Llm {
  providers = $state.raw<Provider[]>([]);
  available = $derived(this.providers.some((p) => p.id === "claude"));

  async look() {
    // Without an answer the option just isn't there; the engine reports its own trouble.
    this.providers = await call<Provider[]>("providers", {}).catch(() => []);
  }
}
export const llm = new Llm();
