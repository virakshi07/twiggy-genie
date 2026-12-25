import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  ArrowDown,
  ArrowUpRight,
  Check,
  ChevronRight,
  Clock3,
  Compass,
  Heart,
  MapPin,
  Menu,
  Minus,
  Plus,
  Sparkles,
  ShoppingBag,
  Star,
  Truck,
  X,
  Zap,
} from "lucide-react";

type Dish = {
  id: string;
  name: string;
  description: string;
  price: number;
  tags: string[];
  color: string;
  accent: string;
  emoji: string;
};

function formatPrice(price: number) {
  return `₹${price.toLocaleString("en-IN")}`;
}

function DishGlyph({ dish }: { dish: Dish }) {
  return (
    <div
      className="dish-glyph"
      style={{
        ["--dish-color" as string]: dish.color,
        ["--dish-accent" as string]: dish.accent,
      }}
    >
      <span className="dish-glow" />
      <span className="dish-plate" />
      <span className="dish-emoji">{dish.emoji}</span>
      <span className="dish-speck dish-speck-one" />
      <span className="dish-speck dish-speck-two" />
    </div>
  );
}

function SectionEyebrow({
  children,
  tone = "light",
}: {
  children: React.ReactNode;
  tone?: "light" | "dark";
}) {
  return (
    <div className={`section-eyebrow ${tone}`}>
      <span className="eyebrow-dot" />
      <span>{children}</span>
    </div>
  );
}

const initial = {
  city: "Bengaluru",
  diet: "veg",
  allergens: [],
  budget: 500,
  address: "City centre",
};
async function api(path: string, data?: any, method?: string) {
  const token = sessionStorage.token || "";
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (token) headers.Authorization = "Bearer " + token;
  const res = await fetch("/api/" + path, {
    method: method || (data !== undefined ? "POST" : "GET"),
    headers,
    body: data !== undefined ? JSON.stringify(data) : undefined,
  });
  const value = await res.json().catch(() => ({}));
  if (!res.ok)
    throw Error(
      typeof value.detail === "string"
        ? value.detail
        : typeof value.error === "string"
          ? value.error
          : "Check your details and try again.",
    );
  return value;
}
const fail = (e: any) => toast.error(e.message);
const icon: any = {
  "North Indian": "🍛",
  "South Indian": "🥘",
  Biryani: "🍚",
  Chinese: "🍜",
  "Street Food": "🥙",
  Seafood: "🍤",
  Healthy: "🥗",
  Desserts: "🍨",
};
export default function Home() {
  const [state, S] = useState<any>({
      profile: initial,
      cart: { items: {} },
      orders: [],
    }),
    [all, A] = useState<any[]>([]),
    [panel, P] = useState(""),
    [prev, V] = useState<any>(),
    [second, B] = useState(false),
    [prompt, setPrompt] = useState(""),
    [menuOpen, setMenuOpen] = useState(false),
    [pointer, setPointer] = useState({ x: 0, y: 0 }),
    [term, T] = useState(""),
    [limit, L] = useState(3),
    [busy, Z] = useState(false),
    [log, G] = useState<any[]>([]),
    [convId, setConvId] = useState<string | null>(null),
    [secret, K] = useState(""),
    [favs, F] = useState<string[]>([]),
    [filter, H] = useState("All"),
    [price, M] = useState(""),
    [eta, E] = useState(""),
    [detail, D] = useState<any>(),
    [rating, R] = useState(""),
    [onlyVeg, O] = useState(false);
  const p = state.profile;
  function refresh(full = false) {
    return Promise.all([
      api("state").then(S),
      full ? api("menu").then(A) : null,
    ]);
  }
  async function init() {
    if (sessionStorage.token) {
      try {
        await refresh(true);
        return;
      } catch {}
    }
    sessionStorage.token = (await api("eval/token", initial)).token;
    await refresh(true);
  }
  useEffect(() => {
    init().catch(fail);
    const cb = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        P("");
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", cb);
    return () => window.removeEventListener("keydown", cb);
  }, []);
  useEffect(() => {
    if (
      !state.orders.some(
        (o: any) => !["CANCELLED", "DELIVERED"].includes(o.status),
      )
    )
      return;
    let timer = setInterval(() => refresh().catch(fail), 6000);
    return () => clearInterval(timer);
  }, [state.orders]);
  const store = "saved:" + (state.email || "guest");
  useEffect(() => F(JSON.parse(localStorage.getItem(store) || "[]")), [store]);
  function heart(id: string) {
    const a = favs.includes(id) ? favs.filter((x) => x !== id) : [...favs, id];
    F(a);
    localStorage.setItem(store, JSON.stringify(a));
  }
  function open(name: string) {
    K("");
    P(name);
    setMenuOpen(false);
    B(false);
  }
  const setCartOpen = (v: boolean) => open(v ? "Cart" : "");
  const cartOpen = panel === "Cart";
  const menu = useMemo(
    () =>
      all
        .map((d, i) => ({
          ...d,
          emoji: icon[d.cuisine] || "🍴",
          tags: [d.veg_type, d.eta + " min", "★ " + d.rating],
          color: ["#ff6f59", "#7c6cf4", "#d9ff71"][i % 3],
          accent: "#ffd166",
          description: d.restaurant + " · " + d.cuisine,
        }))
        .sort((a, b) => b.rating - a.rating || a.eta - b.eta),
    [all],
  );
  const matches = menu.filter(
    (d) =>
      d.available &&
      d.eligible &&
      (!onlyVeg || d.veg_type === "veg") &&
      (filter === "All" ||
        d.cuisine === filter ||
        (filter === "Saved" && favs.includes(d.id))) &&
      (!price || d.price <= +price) &&
      (!eta || d.eta <= +eta) &&
      (!rating || d.rating >= +rating) &&
      (d.name + " " + d.restaurant).toLowerCase().includes(term.toLowerCase()),
  );
  const dishes = matches.slice(0, limit);
  const cart = menu
    .filter((d) => state.cart.items[d.id])
    .map((d) => ({ ...d, quantity: state.cart.items[d.id] }));
  const cartCount = cart.reduce((a, d) => a + d.quantity, 0),
    subtotal = state.cart.total || 0;
  async function change(path: string, data: any = {}) {
    V(null);
    B(false);
    await api(path, data);
    await refresh();
  }
  function addToCart(d: any, quantity = 1) {
    change("cart/items", { dish_id: d.id, quantity })
      .then(() => setCartOpen(true))
      .catch(fail);
  }
  function updateQuantity(id: string, delta: number) {
    change("cart/items", {
      dish_id: id,
      quantity: Math.max(0, state.cart.items[id] + delta),
      replace: true,
    }).catch(fail);
  }
  async function review() {
    try {
      if (!prev) {
        V(await api("orders/preview", {}));
        return;
      }
      if ((prev.over_budget || prev.extra_confirmation) && !second) {
        B(true);
        return;
      }
      await change("orders/confirm", {
        confirmation_id: prev.confirmation_id,
        approve_budget: Boolean(prev.over_budget),
        confirm_again: Boolean(prev.extra_confirmation),
      });
      open("My orders");
    } catch (e) {
      V(null);
      B(false);
      fail(e);
    }
  }
  async function askGenie() {
    if (busy || !prompt.trim()) return;
    const text = prompt.trim();
    if (/^(yes|confirm|haan)$/i.test(text) && prev) {
      setPrompt("");
      open("Cart");
      toast.info("Confirm the total in your cart");
      return;
    }
    Z(true);
    setPrompt("");
    V(null);
    B(false);
    const entry: any = { text, tools: [], message: "", mode: "Gemini · MCP" };
    const history = log.slice(-7);
    G([...history, { ...entry, message: "Thinking…" }]);
    try {
      const res = await fetch("/api/chat/stream", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + sessionStorage.token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          message: text,
          conversation_id: convId,
        }),
      });
      if (!res.ok) throw Error("Please sign in again.");
      const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += value;
        const chunks = buf.split("\n\n");
        buf = chunks.pop() || "";
        for (const chunk of chunks) {
          const dataLine = chunk
            .split("\n")
            .find((l) => l.startsWith("data: "));
          if (!dataLine) continue;
          const item = JSON.parse(dataLine.slice(6));
          if (item.type === "meta" && item.conversation_id) {
            setConvId(item.conversation_id);
            if (item.model) entry.mode = item.model + " · MCP";
          } else if (item.type === "tool_result") {
            entry.tools.push(`${item.tool} — ${item.summary}`);
          } else if (item.type === "delta" && item.text) {
            entry.message += item.text;
          } else if (item.type === "confirmation" && item.pending_confirmation) {
            V(item.pending_confirmation);
            entry.review = true;
          } else if (item.type === "error" && item.message) {
            entry.message = item.message;
          } else if (item.type === "done") {
            if (item.reply) entry.message = item.reply;
            if (item.pending_confirmation) {
              V(item.pending_confirmation);
              entry.review = true;
            }
          }
          G([...history, { ...entry, message: entry.message || "Working…" }]);
        }
      }
      await refresh();
    } catch (e) {
      entry.message = "Unable to finish. Review your cart and retry.";
      G([...history, entry]);
      fail(e);
    } finally {
      Z(false);
    }
  }
  async function profile(ev: any) {
    ev.preventDefault();
    let f = new FormData(ev.target);
    try {
      if (panel === "Login" || panel === "Sign up") {
        const r = await api(panel === "Login" ? "auth/login" : "auth/signup", {
          email: f.get("email"),
          password: f.get("password"),
          profile: p,
        });
        sessionStorage.token = r.token;
        location.reload();
        return;
      }
      await api(
        "profile",
        {
          city: f.get("city"),
          diet: f.get("diet"),
          budget: Number(f.get("budget")),
          address: f.get("address"),
          allergens: f.getAll("allergens"),
        },
        "PUT",
      );
      V(null);
      G([]);
      setConvId(null);
      await refresh(true);
      open("");
      toast.success("Preferences saved");
    } catch (e) {
      fail(e);
    }
  }
  const scrollTo = (id: string) => {
    document
      .getElementById(id)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
    setMenuOpen(false);
  };

  const handlePointerMove = (event: React.MouseEvent<HTMLElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    setPointer({
      x: ((event.clientX - rect.left) / rect.width - 0.5) * 2,
      y: ((event.clientY - rect.top) / rect.height - 0.5) * 2,
    });
  };

  return (
    <div
      className="twiggy-page"
      onMouseMove={handlePointerMove}
      style={
        {
          "--pointer-x": pointer.x,
          "--pointer-y": pointer.y,
        } as React.CSSProperties
      }
    >
      <header className="site-header">
        <button
          className="wordmark"
          onClick={() => scrollTo("top")}
          aria-label="Twiggy Genie home"
        >
          <span className="wordmark-mark">
            <Sparkles size={15} />
          </span>
          <span>
            twiggy<span className="wordmark-genie">genie</span>
          </span>
        </button>
        <nav
          className={`main-nav ${menuOpen ? "open" : ""}`}
          aria-label="Primary navigation"
        >
          <button onClick={() => scrollTo("explore")}>Explore</button>
          <button onClick={() => scrollTo("ask-genie")}>Ask Genie</button>
          {["My orders", "Connect AI", "Profile"].map((x) => (
            <button key={x} onClick={() => open(x)}>
              {x}
            </button>
          ))}
        </nav>
        <div className="header-actions">
          <button onClick={() => open("Profile")} className="location-chip">
            <MapPin size={14} />
            <span>{p.city}</span>
          </button>
          <button
            className="cart-button"
            onClick={() => setCartOpen(true)}
            aria-label={`Open cart with ${cartCount} items`}
          >
            <ShoppingBag size={17} />
            <span>{cartCount || "Cart"}</span>
            {cartCount > 0 && <b>{cartCount}</b>}
          </button>
          <button
            className="mobile-menu"
            onClick={() => setMenuOpen((value) => !value)}
            aria-label="Toggle navigation"
          >
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </header>

      <main>
        <section
          id="top"
          className="hero-section"
          onMouseLeave={() => setPointer({ x: 0, y: 0 })}
        >
          <div className="hero-copy">
            <SectionEyebrow>AI food concierge / 01</SectionEyebrow>
            <h1>
              Tell me
              <br />
              <span>the mood.</span>
              <br />
              I’ll find
              <br />
              <em>the bite.</em>
            </h1>
            <p className="hero-subcopy">
              Food that gets your group chat, your spice tolerance, and the
              exact kind of hungry you are.
            </p>
            <div className="hero-actions">
              <button
                className="button button-primary"
                onClick={() => scrollTo("ask-genie")}
              >
                Ask the Genie <ArrowUpRight size={17} />
              </button>
              <button className="text-link" onClick={() => scrollTo("explore")}>
                Explore the menu <ArrowDown size={16} />
              </button>
            </div>
            <button className="hero-proof" onClick={() => open("Profile")}>
              {p.city} · {p.diet} · ₹{p.budget} budget · Edit preferences ↗
            </button>
          </div>
          <div
            className="hero-visual"
            aria-label="A glowing genie chef orb surrounded by floating ingredients"
            role="img"
          >
            <div className="hero-orbit orbit-one" />
            <div className="hero-orbit orbit-two" />
            <div
              className="hero-scene-shell"
              style={{
                transform:
                  "translate3d(calc(var(--pointer-x) * -8px), calc(var(--pointer-y) * -6px), 0) scale(1.04)",
              }}
            >
              <img
                className="hero-scene-image"
                src="/assets/hero-scene.png"
                alt="Glowing genie chef orb with tacos, lime, chilli, and herbs"
              />
            </div>
            <div className="hero-sticker sticker-top">
              <Zap size={12} /> personal picks
            </div>
            <div className="hero-sticker sticker-bottom">
              ask Genie <ArrowUpRight size={12} />
            </div>
            <div className="hero-ingredient ingredient-lime">lime</div>
            <div className="hero-ingredient ingredient-chilli">chilli</div>
            <img
              className="genie-layer"
              src="/assets/genie-mascot.png"
              alt="3D Twiggy Genie chef mascot"
              style={{
                transform:
                  "translate3d(calc(var(--pointer-x) * 13px), calc(var(--pointer-y) * 10px), 0)",
              }}
            />
          </div>
          <div className="scroll-cue">
            <span>Scroll to discover</span>
            <span className="scroll-line" />
          </div>
        </section>
        <section id="explore" className="explore-section section-light">
          <div className="section-heading-row">
            <div>
              <SectionEyebrow tone="dark">The short list / 02</SectionEyebrow>
              <h2>
                Good food.
                <br />
                <span>Less scrolling.</span>
              </h2>
            </div>
            <p className="section-intro">
              The Genie reads the room, then makes a shortlist. Start here if
              you already know you want something delicious.
            </p>
          </div>

          <div className="controls" onChange={() => L(3)}>
            <input
              placeholder="Dish or restaurant"
              value={term}
              onChange={(e) => T(e.target.value)}
            />
            <select
              aria-label="Cuisine"
              value={filter}
              onChange={(e) => H(e.target.value)}
            >
              {["All", "Saved", ...new Set(menu.map((d) => d.cuisine))].map(
                (c) => (
                  <option key={c}>{c}</option>
                ),
              )}
            </select>
            <input
              type="number"
              placeholder="Max ₹"
              value={price}
              onChange={(e) => M(e.target.value)}
            />
            <input
              type="number"
              placeholder="Max min"
              value={eta}
              onChange={(e) => E(e.target.value)}
            />
            <input
              type="number"
              placeholder="Min ★"
              value={rating}
              onChange={(e) => R(e.target.value)}
            />
            <label>
              <input
                type="checkbox"
                checked={onlyVeg}
                onChange={(e) => O(e.target.checked)}
              />{" "}
              Veg
            </label>
          </div>
          {!matches.length && (
            <p>No matches. Try another filter or review your profile.</p>
          )}
          <div className="dish-grid">
            {dishes.map((dish, index) => (
              <article
                className={`dish-card ${index === 0 ? "featured" : ""}`}
                key={dish.id}
              >
                <div className="dish-card-top">
                  <span className="dish-index">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <button
                    className="heart-button"
                    onClick={() => heart(dish.id)}
                    aria-label={`Save ${dish.name}`}
                  >
                    <Heart
                      fill={favs.includes(dish.id) ? "currentColor" : "none"}
                      size={17}
                    />
                  </button>
                </div>
                <button
                  aria-label={"Details for " + dish.name}
                  onClick={() => {
                    D(dish);
                    open("Dish");
                  }}
                >
                  <DishGlyph dish={dish} />
                </button>
                <div className="dish-card-copy">
                  <div className="tag-row">
                    {dish.tags.map((tag) => (
                      <span className="tag" key={tag}>
                        {tag}
                      </span>
                    ))}
                  </div>
                  <h3>{dish.name}</h3>
                  <p>{dish.description}</p>
                </div>
                <div className="dish-card-bottom">
                  <strong>
                    {formatPrice(dish.price)} <small>/ serving</small>
                  </strong>
                  <button
                    className="add-button"
                    onClick={() => addToCart(dish)}
                    aria-label={`Add ${dish.name} to cart`}
                  >
                    <Plus size={18} />
                  </button>
                </div>
              </article>
            ))}
          </div>
          <div className="explore-footer">
            <button onClick={() => L(limit >= matches.length ? 3 : limit + 6)}>
              {limit < matches.length
                ? "Show more · " + matches.length + " dishes"
                : "Back to shortlist"}
            </button>
            <button
              className="text-link dark-link"
              onClick={() => scrollTo("ask-genie")}
            >
              Need a better match? Ask Genie <ArrowUpRight size={16} />
            </button>
          </div>
        </section>
        <section id="ask-genie" className="ask-section">
          <div className="ask-backdrop-word">ASK</div>
          <div className="ask-visual">
            <div className="ask-orb">
              <span className="orb-face">✦</span>
              <span className="orb-pulse" />
            </div>
            <div className="ask-satellite satellite-one">no judgement</div>
            <div className="ask-satellite satellite-two">big flavour</div>
            <div className="ask-satellite satellite-three">just right</div>
          </div>
          <div className="ask-copy">
            <SectionEyebrow>Meet your Genie / 03</SectionEyebrow>
            <h2>
              What are we
              <br />
              <span>feeling?</span>
            </h2>
            <p>
              Say it like you’d say it to a friend. English, Hinglish, half a
              sentence — the Genie is listening.
            </p>

            <div aria-live="polite" className="conversation">
              {log.map((m, i) => (
                <div className="genie-response" key={i}>
                  <b>You · {m.text}</b>
                  <p>{m.message}</p>
                  <details>
                    <summary>
                      {m.mode || "Genie"} · {m.tools.length} tool calls
                    </summary>
                    {m.tools.map((t: string, j: number) => (
                      <div key={j}>
                        {j + 1}. {t}
                      </div>
                    ))}
                  </details>
                  {m.ids?.map((id: string) => {
                    let d = menu.find((v) => v.id === id);
                    return (
                      d && (
                        <button
                          className="response-dish"
                          key={id}
                          disabled={busy}
                          onClick={() =>
                            m.swap
                              ? change("cart/items", {
                                  dish_id: m.swap,
                                  quantity: 0,
                                  replace: true,
                                })
                                  .then(() =>
                                    change("cart/items", {
                                      dish_id: id,
                                      quantity: m.qty || 1,
                                    }),
                                  )
                                  .then(() => open("Cart"))
                                  .catch(fail)
                              : addToCart(d, m.qty || 1)
                          }
                        >
                          <DishGlyph dish={d} />
                          <span>
                            <strong>{d.name}</strong>
                            <small>
                              {d.restaurant} · ₹{d.price} × {m.qty || 1} ·{" "}
                              {d.eta} min · {m.swap ? "Swap" : "Add"}
                            </small>
                          </span>
                          <Plus />
                        </button>
                      )
                    );
                  })}
                  {m.review && (
                    <button
                      className="button button-primary"
                      onClick={() => open("Cart")}
                    >
                      Review cart
                    </button>
                  )}
                </div>
              ))}
            </div>
            <div className="genie-prompt">
              <div className="prompt-input-wrap">
                <Sparkles size={17} />
                <input
                  disabled={busy}
                  placeholder="Spicy veg under ₹300"
                  aria-label="Tell the Genie what you want"
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={(event) => event.key === "Enter" && askGenie()}
                />
                <button onClick={askGenie} aria-label="Submit food mood">
                  <ArrowUpRight size={18} />
                </button>
              </div>

              <div className="mood-chips">
                {["Spicy under ₹300", "Make it two", "Preview"].map((t) => (
                  <button key={t} onClick={() => setPrompt(t)}>
                    {t}
                  </button>
                ))}
                <button
                  onClick={() => {
                    const Speech =
                      (window as any).SpeechRecognition ||
                      (window as any).webkitSpeechRecognition;
                    if (!Speech)
                      return toast.info("Use Chrome for voice input");
                    const mic = new Speech();
                    mic.lang = "en-IN";
                    mic.onresult = (e: any) =>
                      setPrompt(e.results[0][0].transcript);
                    mic.onerror = () => toast.error("Microphone unavailable");
                    mic.start();
                    toast.info("Listening…");
                  }}
                >
                  Voice
                </button>
              </div>
            </div>
          </div>
        </section>
        <section className="how-section section-light">
          <div className="section-heading-row how-heading">
            <div>
              <SectionEyebrow tone="dark">No menu maze / 04</SectionEyebrow>
              <h2>
                Three taps
                <br />
                <span>to your yes.</span>
              </h2>
            </div>
            <p className="section-intro">
              Good ordering should feel like a little bit of magic and
              absolutely no admin.
            </p>
          </div>
          <div className="steps-grid">
            <div className="step-card">
              <span className="step-number">01</span>
              <div className="step-icon step-icon-coral">
                <Sparkles size={22} />
              </div>
              <h3>Tell us the vibe</h3>
              <p>
                Craving, budget, spice, dietary needs — drop the details or keep
                it delightfully vague.
              </p>
            </div>
            <div className="step-card">
              <span className="step-number">02</span>
              <div className="step-icon step-icon-lime">
                <Compass size={22} />
              </div>
              <h3>Get a shortlist</h3>
              <p>
                The Genie scans the good stuff and brings back a few options
                worth your appetite.
              </p>
            </div>
            <div className="step-card">
              <span className="step-number">03</span>
              <div className="step-icon step-icon-lavender">
                <Truck size={22} />
              </div>
              <h3>Track the happy</h3>
              <p>
                Order with confidence, then watch your dinner make its way
                across the city.
              </p>
            </div>
          </div>
        </section>
        {state.orders.length > 0 && (
          <section className="tracking-section">
            <div className="tracking-map">
              <span className="map-label map-label-one">home</span>
              <span className="map-label map-label-two">twiggy kitchen</span>
              <div className="route route-one" />
              <div className="route route-two" />
              <div className="map-pin pin-home">
                <MapPin size={18} />
              </div>
              <div className="map-pin pin-kitchen">
                <span>🌮</span>
              </div>
              <div className="scooter">🛵</div>
              <div className="map-grid" />
            </div>
            <div className="tracking-copy">
              <SectionEyebrow>Already on the way / 05</SectionEyebrow>
              <h2>
                Your cravings
                <br />
                <span>have left the building.</span>
              </h2>
              <p>
                From kitchen spark to doorstep joy, the Genie keeps the route
                warm and the updates short.
              </p>
              <div className="tracking-status">
                <div className="status-check">
                  <Check size={16} />
                </div>
                <div>
                  <strong>{state.orders[0].status.replaceAll("_", " ")}</strong>
                  <span>Simulated order · ₹{state.orders[0].cart.total}</span>
                </div>
                <ChevronRight size={19} />
              </div>
            </div>
          </section>
        )}{" "}
      </main>

      <footer className="site-footer">
        <div className="footer-top">
          <div>
            <button
              className="wordmark footer-wordmark"
              onClick={() => scrollTo("top")}
            >
              <span className="wordmark-mark">
                <Sparkles size={15} />
              </span>
              <span>
                twiggy<span className="wordmark-genie">genie</span>
              </span>
            </button>
            <p>Your cravings, understood.</p>
          </div>
          <div className="footer-links">
            <button onClick={() => scrollTo("explore")}>Explore</button>
            <button onClick={() => scrollTo("ask-genie")}>Ask Genie</button>
            <button onClick={() => open("My orders")}>My orders</button>
          </div>
          <button className="footer-back" onClick={() => scrollTo("top")}>
            Back to top <ArrowUpRight size={16} />
          </button>
        </div>
        <div className="footer-bottom">
          <span>© 2026 Twiggy Genie</span>
          <span>Made for the hungry & curious</span>
          <span>Simulated delivery</span>
        </div>
      </footer>

      {panel && !cartOpen && (
        <div className="cart-overlay" onClick={() => open("")}>
          <aside
            role="dialog"
            aria-label={panel}
            className="cart-drawer extra"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="cart-head">
              <h2>{panel}</h2>
              <button
                className="close-button"
                onClick={() => open("")}
                aria-label="Close"
              >
                <X />
              </button>
            </div>
            {panel === "Profile" && (
              <>
                <b>{state.email || "Guest · 24 hour session"}</b>
                {!state.email ? (
                  <div>
                    <button onClick={() => open("Login")}>Login</button> ·{" "}
                    <button onClick={() => open("Sign up")}>Sign up</button>
                  </div>
                ) : (
                  <button
                    onClick={async () => {
                      await api("auth/logout", {});
                      sessionStorage.clear();
                      location.reload();
                    }}
                  >
                    Log out
                  </button>
                )}
                <form onSubmit={profile}>
                  City
                  <select name="city" defaultValue={p.city}>
                    {[
                      "Bengaluru",
                      "Pune",
                      "Mumbai",
                      "Hyderabad",
                      "Chennai",
                      "Delhi",
                    ].map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                  Delivery address
                  <input required name="address" defaultValue={p.address} />
                  Diet
                  <select name="diet" defaultValue={p.diet}>
                    {["veg", "nonveg", "jain", "eggetarian"].map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                  Budget (₹)
                  <input
                    type="number"
                    min="1"
                    required
                    name="budget"
                    defaultValue={p.budget}
                  />
                  <b>Avoid these listed allergens</b>
                  {[
                    "peanut",
                    "tree_nut",
                    "gluten",
                    "dairy",
                    "egg",
                    "soy",
                    "shellfish",
                  ].map((a) => (
                    <label key={a}>
                      <input
                        type="checkbox"
                        name="allergens"
                        value={a}
                        defaultChecked={p.allergens.includes(a)}
                      />{" "}
                      {a.replace("_", " ")}
                    </label>
                  ))}
                  <small>
                    Changes clear incompatible carts. ETA uses your city centre.
                  </small>
                  <button className="button button-primary">
                    Save preferences
                  </button>
                </form>
              </>
            )}
            {["Login", "Sign up"].includes(panel) && (
              <form onSubmit={profile}>
                <p>
                  Signing in switches carts. New accounts inherit your guest
                  preferences.
                </p>
                Email
                <input required type="email" name="email" />
                Password
                <input required minLength={8} type="password" name="password" />
                <button className="button button-primary">{panel}</button>
              </form>
            )}
            {panel === "My orders" && (
              <>
                {!state.orders.length && (
                  <p>No orders yet. Start with Ask Genie.</p>
                )}
                {state.orders.map((o: any) => (
                  <div className="ticket" key={o.order_id}>
                    <b>{o.status.replaceAll("_", " ")}</b>
                    <p>
                      #{o.order_id.slice(-8)} · ₹{o.cart.total}
                    </p>
                    {Object.entries(o.cart.items).map(([id, n]) => (
                      <p key={id}>
                        {String(n)} ×{" "}
                        {menu.find((d) => d.id === id)?.name || id}
                      </p>
                    ))}
                    {["PLACED", "ACCEPTED"].includes(o.status) && (
                      <button
                        onClick={() =>
                          change("orders/" + o.order_id + "/cancel").catch(fail)
                        }
                      >
                        Cancel order
                      </button>
                    )}
                  </div>
                ))}
                <small>Simulated delivery · updates every six seconds</small>
              </>
            )}
            {panel === "Connect AI" && (
              <>
                <p>Use Streamable HTTP with a compatible MCP client.</p>
                <code>{location.origin}/mcp</code>
                <p>
                  Create a separate bearer token for this account. It grants
                  access to your cart and orders for 24 hours.
                </p>
                <button
                  className="button button-primary"
                  onClick={() =>
                    api("auth/mcp-token", {})
                      .then((r) => K(r.token))
                      .catch(fail)
                  }
                >
                  Generate token
                </button>
                <button
                  onClick={() =>
                    api("auth/revoke-others", {})
                      .then(() => {
                        K("");
                        toast.success("Other sessions revoked");
                      })
                      .catch(fail)
                  }
                >
                  Revoke all other sessions
                </button>
                {secret && (
                  <>
                    <code>{secret}</code>
                    <button
                      onClick={() =>
                        navigator.clipboard
                          .writeText(secret)
                          .then(() => toast.success("Copied"))
                          .catch(fail)
                      }
                    >
                      Copy token
                    </button>
                  </>
                )}
              </>
            )}
            {panel === "Dish" && detail && (
              <>
                <DishGlyph dish={detail} />
                <h3>{detail.name}</h3>
                <p>{detail.description}</p>
                <b>
                  ₹{detail.price} · {detail.eta} min · ★ {detail.rating}
                </b>
                <p>
                  {detail.veg_type} · Spice {detail.spice_level}/5 ·{" "}
                  {detail.jain_friendly ? "Jain-friendly" : "Not marked Jain"}
                </p>
                <p>
                  Listed allergens —{" "}
                  {detail.allergens.join(", ") || "none listed"}
                </p>
                <button
                  className="button button-primary"
                  onClick={() => addToCart(detail)}
                >
                  Add to cart
                </button>
                <button
                  onClick={() => {
                    T(detail.restaurant);
                    H("All");
                    open("");
                    scrollTo("explore");
                  }}
                >
                  See restaurant menu
                </button>
              </>
            )}
          </aside>
        </div>
      )}
      {cartOpen && (
        <div className="cart-overlay" onClick={() => setCartOpen(false)}>
          <aside
            className="cart-drawer"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="cart-head">
              <div>
                <SectionEyebrow tone="dark">Your little feast</SectionEyebrow>
                <h2>
                  Cart <span>({cartCount})</span>
                </h2>
              </div>
              <button
                className="close-button"
                onClick={() => setCartOpen(false)}
                aria-label="Close cart"
              >
                <X size={20} />
              </button>
            </div>
            {cart.length === 0 ? (
              <div className="empty-cart">
                <div className="empty-orb">
                  <Sparkles size={24} />
                </div>
                <h3>It’s a little empty in here.</h3>
                <p>
                  Give the Genie a mood and we’ll get the good stuff moving.
                </p>
                <button
                  className="button button-primary"
                  onClick={() => {
                    setCartOpen(false);
                    scrollTo("ask-genie");
                  }}
                >
                  Ask Genie <ArrowUpRight size={17} />
                </button>
              </div>
            ) : (
              <>
                <div className="cart-lines">
                  {cart.map((item) => (
                    <div className="cart-line" key={item.id}>
                      <DishGlyph dish={item} />
                      <div className="cart-line-info">
                        <strong>{item.name}</strong>
                        <span>
                          {formatPrice(item.price)} · {item.restaurant} ·{" "}
                          {item.eta} min · {item.veg_type} · Allergens:{" "}
                          {item.allergens.join(", ") || "none listed"}
                        </span>
                        <div className="quantity">
                          <button
                            onClick={() => updateQuantity(item.id, -1)}
                            aria-label={`Decrease ${item.name}`}
                          >
                            <Minus size={13} />
                          </button>
                          <b>{item.quantity}</b>
                          <button
                            onClick={() => updateQuantity(item.id, 1)}
                            aria-label={`Increase ${item.name}`}
                          >
                            <Plus size={13} />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="cart-summary">
                  <div>
                    <span>Subtotal</span>
                    <strong>{formatPrice(subtotal)}</strong>
                  </div>
                  <p>
                    {p.address} · {p.city} · {p.diet} · Listed allergens
                    checked.{" "}
                    {prev && (prev.extra_confirmation || prev.over_budget)
                      ? "Extra approval required. Budget ₹" + p.budget
                      : ""}
                  </p>
                  <button
                    className="button button-primary checkout-button"
                    onClick={review}
                  >
                    {second
                      ? "Approve ₹" + subtotal + " again"
                      : prev
                        ? "Yes, order ₹" + subtotal
                        : "Review order"}{" "}
                    <ArrowUpRight size={17} />
                  </button>
                </div>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
