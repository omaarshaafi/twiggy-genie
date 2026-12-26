import { useState } from "react";
import { api } from "../api";

const TOOLS: [string, string][] = [
  ["search_restaurants", "Find dishes that fit and are safe for you"],
  ["get_menu", "Read one restaurant's menu"],
  ["add_to_cart", "Add, change or remove a dish"],
  ["view_cart", "See the cart"],
  ["preview_order", "Check the order and get a confirmation id"],
  ["place_order", "Order, only with that id"],
  ["track_order", "See where the food is"],
  ["cancel_order", "Cancel before it leaves the kitchen"],
];

export function ConnectPage() {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const url = `${location.origin}/mcp`;
  const shown = token || "YOUR_TOKEN";

  async function create() {
    try {
      setToken((await api<{ token: string }>("/api/mcp-token", "POST")).token);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="page">
      <h1>Order from any assistant</h1>
      <p>
        Twiggy is an MCP server. Connect Claude, Cursor or any other MCP client, and it can order for you with the same diet, allergy
        and confirmation rules as Genie.
      </p>
      <button className="primary" onClick={create}>
        {token ? "Create another token" : "Create my token"}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {token && (
        <>
          <Snippet title="Your token" text={token} />
          <p className="muted">
            Copy it now, because it isn't shown again. Anyone who has it can order as you. It works for 30 days.
          </p>
        </>
      )}
      <Snippet title="Server address" text={url} />
      <Snippet title="Claude Code" text={`claude mcp add --transport http twiggy ${url} --header "Authorization: Bearer ${shown}"`} />
      <Snippet
        title="Cursor, in .cursor/mcp.json"
        text={JSON.stringify({ mcpServers: { twiggy: { url, headers: { Authorization: `Bearer ${shown}` } } } }, null, 2)}
      />
      <Snippet
        title="Claude Desktop, in claude_desktop_config.json"
        text={JSON.stringify(
          {
            mcpServers: {
              twiggy: {
                command: "npx",
                args: ["-y", "mcp-remote", url, "--header", "Authorization:${TWIGGY_AUTH}"],
                env: { TWIGGY_AUTH: `Bearer ${shown}` },
              },
            },
          },
          null,
          2,
        )}
      />
      <h2>The eight tools</h2>
      <dl className="tools">
        {TOOLS.map(([name, use]) => (
          <div key={name}>
            <dt>
              <code>{name}</code>
            </dt>
            <dd>{use}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Snippet({ title, text }: { title: string; text: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <figure className="snippet">
      <figcaption>
        {title}
        <button onClick={copy} aria-label={`Copy: ${title}`}>
          {copied ? "Copied" : "Copy"}
        </button>
      </figcaption>
      <pre tabIndex={0}>{text}</pre>
    </figure>
  );
}
