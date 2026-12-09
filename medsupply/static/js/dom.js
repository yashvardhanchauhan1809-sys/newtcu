/**
 * Small DOM helpers. Content is always built from nodes and text, never from innerHTML,
 * so no value from the server can be interpreted as markup.
 */

const SVG_NS = "http://www.w3.org/2000/svg";

/** Create an HTML element. Attributes whose value is null, undefined or false are skipped. */
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  applyAttributes(node, attributes);
  node.append(...flatten(children));
  return node;
}

/** Create an element in the SVG namespace. */
export function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  applyAttributes(node, attributes);
  node.append(...flatten(children));
  return node;
}

/** Replace all children of a container in one operation. */
export function setChildren(container, children) {
  container.replaceChildren(...flatten(children));
}

function applyAttributes(node, attributes) {
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    node.setAttribute(name, value === true ? "" : String(value));
  }
}

function flatten(children) {
  return children
    .flat()
    .filter((child) => child !== null && child !== undefined && child !== false);
}
