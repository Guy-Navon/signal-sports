import React from "react";
import { act, create } from "react-test-renderer";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import AuthScene from "@/pages/AuthScene";
import Onboarding from "@/pages/Onboarding";
import PageNotFound from "@/lib/PageNotFound";
import { GROUND_STORAGE_KEY } from "@/components/signal-ui/ground";

vi.mock("@/context/AppContext", () => ({ useApp: () => ({ activeProfile: null }) }));
vi.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: null, refreshSession: vi.fn() }) }));
vi.mock("@/api/client", () => ({ completeMeOnboarding: vi.fn() }));

/** @param {string | null} stored */
function storeGround(stored) {
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (key) => (key === GROUND_STORAGE_KEY ? stored : null),
      setItem: () => {},
    },
  });
}

/** The data-ground of the one `.signal-ui` root a screen renders. */
function renderedGround(element) {
  /** @type {import("react-test-renderer").ReactTestRenderer} */
  let renderer = /** @type {any} */ (null);
  act(() => {
    renderer = create(<MemoryRouter>{element}</MemoryRouter>);
  });
  const roots = renderer.root.findAll((node) =>
    typeof node.type === "string" && String(node.props.className ?? "").split(" ").includes("signal-ui"));
  const grounds = roots.map((node) => node.props["data-ground"]);
  act(() => renderer.unmount());
  return grounds;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

// #658: a signed-out visitor can switch to dark (and back) on the sign-in
// screens; the choice lands in the shell's storage key so the app follows it.
describe("auth scene ground toggle", () => {
  /** @param {string | null} stored */
  function mountWithStorage(stored) {
    const store = new Map(stored === null ? [] : [[GROUND_STORAGE_KEY, stored]]);
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (key) => store.get(key) ?? null,
        setItem: (key, value) => store.set(key, value),
      },
    });
    /** @type {import("react-test-renderer").ReactTestRenderer} */
    let renderer = /** @type {any} */ (null);
    act(() => {
      renderer = create(<MemoryRouter><AuthScene title="התחברות"><p>x</p></AuthScene></MemoryRouter>);
    });
    const root = () => renderer.root.find((node) =>
      typeof node.type === "string" && String(node.props.className ?? "").split(" ").includes("signal-ui"));
    const toggle = () => renderer.root.find((node) =>
      node.type === "button" && String(node.props.className ?? "").includes("sg-auth-ground"));
    return { store, root, toggle, unmount: () => act(() => renderer.unmount()) };
  }

  it("goes from white to dark and back, and persists each choice", () => {
    const view = mountWithStorage(null);
    expect(view.toggle().props["aria-pressed"]).toBe(false);
    act(() => view.toggle().props.onClick());
    expect(view.root().props["data-ground"]).toBe("dark");
    expect(view.toggle().props["aria-pressed"]).toBe(true);
    expect(view.store.get(GROUND_STORAGE_KEY)).toBe("dark");
    act(() => view.toggle().props.onClick());
    expect(view.root().props["data-ground"]).toBe("light");
    expect(view.store.get(GROUND_STORAGE_KEY)).toBe("light");
    view.unmount();
  });

  it("goes from the soft ground to dark", () => {
    const view = mountWithStorage("soft");
    act(() => view.toggle().props.onClick());
    expect(view.root().props["data-ground"]).toBe("dark");
    view.unmount();
  });
});

// #504: the standalone consumer screens (login family, 404, welcome) follow the
// ground the reader picked in the shell, and stay white when nothing is stored.
describe("standalone screens follow the chosen ground", () => {
  const screens = {
    "auth scene": <AuthScene title="התחברות"><p>x</p></AuthScene>,
    "404": <PageNotFound />,
    welcome: <Onboarding />,
  };

  for (const [name, element] of Object.entries(screens)) {
    it(`${name}: uses the stored ground`, () => {
      for (const ground of ["soft", "dark", "light"]) {
        storeGround(ground);
        expect(renderedGround(element)).toEqual([ground]);
      }
    });

    it(`${name}: stays white with nothing stored, a bad value or no storage`, () => {
      storeGround(null);
      expect(renderedGround(element)).toEqual(["light"]);
      storeGround("neon");
      expect(renderedGround(element)).toEqual(["light"]);
      vi.stubGlobal("window", {
        get localStorage() { throw new Error("SecurityError"); },
      });
      expect(renderedGround(element)).toEqual(["light"]);
    });
  }
});
