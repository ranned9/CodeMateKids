/** 逻辑坐标布局：绘制顺序、命中区域与放置目标共用同一份几何。 */

import { buildTargets, EXPR_SLOTS_ENABLED } from "./targets.js";
import { bodyStatements, STACK_START, workspaceStacks } from "./model.js";
import { workspaceOwnerId } from "./workspace.js";

export const LAYOUT = {
  WIDTH: 272,
  HEADER: 36,
  FIELD: 24,
  CAP: 10,
  GAP: 4,
  INDENT: 18,
  BODY_MIN: 30,
  BODY_PAD: 6,
  START_X: STACK_START.x,
  START_Y: STACK_START.y,
};

/** 判断积木嵌进「如果」时，上下各留的空隙和右侧留白。 */
const INLINE_SLOT_PAD = 4;
const INLINE_RIGHT_PAD = 12;

const DEFAULT_VIEWPORT = { w: 720, h: 460, scrollX: 0, scrollY: 0 };

const COMPACT_BLOCKS = {
  "event.start": { width: 98 },
  "motion.move": { width: 98 },
  "motion.turn_left": { width: 156, labels: [["左转", 12]], fields: { degrees: [52, 90] } },
  "motion.turn_right": { width: 156, labels: [["右转", 12]], fields: { degrees: [52, 90] } },
  "motion.face": {
    width: 194,
    labels: [["面向", 12], ["方向", 156]],
    fields: { degrees: [52, 88] },
  },
  "control.repeat": { width: 132, labels: [["重复", 12], ["次", 105]], fields: { times: [49, 49] } },
  "control.repeat_until": { width: 210, labels: [["重复执行直到", 12]], fields: { condition: [106, 92] } },
  "control.if": { width: 200, labels: [["如果", 12]], fields: { condition: [48, 140] } },
  "control.else": { width: 116 },
  "sense.front_obstacle": { width: 170 },
  "sense.front_clear": { width: 186 },
  "sense.at_label": { width: 154, labels: [["在", 12]], fields: { label: [36, 106] } },
  "sense.not_at_label": { width: 168, labels: [["不在", 12]], fields: { label: [48, 106] } },
};

export function numberControlRect({ x, y, w, h }) {
  const labelWidth = Math.min(43, Math.floor(w * 0.38));
  return { x: x + labelWidth, y: y + 2, w: Math.min(106, w - labelWidth - 4), h: h - 4 };
}

export function fieldControlRect(field) {
  return field.inHeader ? field.rect : numberControlRect(field.rect);
}

/**
 * @param {any} root
 * @param {Map<string, any>} definitions
 * @param {{w:number,h:number,scrollY:number}} [viewport]
 */
export function computeLayout(root, definitions, viewport = DEFAULT_VIEWPORT) {
  const view = { ...DEFAULT_VIEWPORT, ...(viewport || {}) };
  const blockWidth = view.blockWidth ?? LAYOUT.WIDTH;
  const collector = {
    nodes: [],
    sections: {},
    blocks: [],
    slots: [],
    order: 0,
  };
  let height = 180;
  const stacks = workspaceStacks(root);
  if (!stacks.length) {
    collector.slots.push({
      type: "root",
      x: LAYOUT.START_X,
      y: LAYOUT.START_Y,
      w: LAYOUT.WIDTH,
      h: 64,
    });
  } else {
    for (const [group, stack] of stacks.entries()) {
      let y = stack.y;
      collector.group = group;
      collector.order = 0;
      for (const node of bodyStatements([stack.root])) {
        y = layoutBlock(node, stack.x, y, blockWidth, 0, workspaceOwnerId(root, stack), definitions, collector).bottom;
      }
      height = Math.max(height, y + 40);
    }
  }

  let contentWidth = blockWidth;
  for (const node of collector.nodes) {
    contentWidth = Math.max(contentWidth, node.rect.x + node.rect.w);
    node.visible =
      node.rect.y + node.rect.h >= view.scrollY - 40 &&
      node.rect.y <= view.scrollY + view.h + 40 &&
      node.rect.x + node.rect.w >= view.scrollX - 40 &&
      node.rect.x <= view.scrollX + view.w + 40;
  }

  const drawOrder = [];
  for (const node of collector.nodes) {
    if (!node.visible) {
      continue;
    }
    if (node.isContainer) {
      drawOrder.push({ blockId: node.blockId, layer: "shell", depth: node.depth, order: node.order, group: node.group });
    }
    drawOrder.push({ blockId: node.blockId, layer: "block", depth: node.depth, order: node.order, group: node.group });
    drawOrder.push({ blockId: node.blockId, layer: "state", depth: node.depth, order: node.order, group: node.group });
  }
  drawOrder.sort((a, b) => {
    if (a.group !== b.group) {
      return a.group - b.group;
    }
    const rank = { shell: 0, block: 1, state: 2 };
    if (rank[a.layer] !== rank[b.layer]) {
      return rank[a.layer] - rank[b.layer];
    }
    if (a.depth !== b.depth) {
      return a.depth - b.depth;
    }
    return a.order - b.order;
  });

  const layout = {
    nodes: collector.nodes,
    drawOrder,
    sections: collector.sections,
    targets: [],
    blocks: collector.blocks,
    slots: collector.slots,
    height,
    contentWidth,
    viewport: view,
  };
  layout.targets = buildTargets(layout, { exprSlotsEnabled: EXPR_SLOTS_ENABLED });
  return layout;
}

function layoutBlock(node, x, y, width, depth, ownerId, definitions, collector) {
  const definition = definitions.get(node.kind);
  const parentBlockId = depth === 0 ? null : ownerId.replace(/^expr:/, "");
  const order = collector.order;
  collector.order += 1;

  if (!definition) {
    const unknownHeight = 48;
    collector.nodes.push({
      blockId: node.blockId,
      kind: node.kind,
      depth,
      ownerId,
      group: collector.group,
      rect: { x, y, w: width, h: unknownHeight },
      layer: "block",
      order,
      visible: true,
      isContainer: false,
      parentBlockId,
      fields: [],
      portMarks: [],
      unknown: true,
    });
    collector.sections[node.blockId] = {
      header: { x, y, w: width, h: unknownHeight },
      bodyBox: null,
      foot: { x, y: y + unknownHeight, w: width, h: 0 },
    };
    collector.blocks.push({
      node,
      def: null,
      depth,
      x,
      y,
      w: width,
      h: unknownHeight,
      headerH: unknownHeight,
      fields: [],
      bodyArea: null,
      unknown: true,
    });
    collector.slots.push({ type: "next", ownerId: node.blockId, x, y: y + 44, w: width, h: 12, depth });
    return { bottom: y + unknownHeight + LAYOUT.GAP, width };
  }

  const ports = definition.ports || [];
  const hasBody = ports.some((port) => port.portType === "statement-body");
  const hasNext = ports.some((port) => port.portType === "statement-next");
  const nestedNumber = node.kind === "value.number" && ownerId.startsWith("expr:");
  const compact = nestedNumber
    ? { width, height: 30, labels: [], fields: { value: [4, width - 8] } }
    : COMPACT_BLOCKS[node.kind];
  const labels = compact?.labels ? [...compact.labels] : null;
  const fallbackWidth = width;
  width = compact?.width ?? width;
  const fieldDefinitions = definition.fields || [];
  const titleHeight = compact?.height ?? LAYOUT.HEADER;
  let fieldY = y + titleHeight;
  const fields = [];

  for (const field of fieldDefinitions) {
    const value = node.inputs?.[field.name];
    const nestedValue = Boolean(value && typeof value === "object");
    const inlineNumber = (node.kind === "value.number" && field.name === "value")
      || (field.acceptsNumberBlock && !nestedValue);
    const inline = compact?.fields?.[field.name];
    const rect = inline ? {
      x: x + inline[0],
      y: y + (nestedValue ? INLINE_SLOT_PAD : 5),
      w: inline[1],
      h: nestedValue ? 30 : titleHeight - 10,
    } : {
      x: x + 12,
      y: fieldY + 2,
      w: width - 24,
      h: inlineNumber ? 30 : LAYOUT.FIELD - 6,
    };
    if (field.valueType === "expression" || (field.acceptsNumberBlock && nestedValue) || field.acceptsBooleanBlock) {
      if (!inline) {
        const inset = Math.min(12, Math.max(0, (width - 120) / 2));
        rect.x = x + inset;
        rect.w = width - 2 * inset;
        // 不画字段名时把插槽上移，避免留出一条空白。
        rect.y = fieldY + (field.hideLabel ? 6 : 17);
        rect.h = 23;
      }
      if (nestedValue) {
        const child = layoutBlock(
          value, rect.x, rect.y, rect.w, depth + 1, `expr:${node.blockId}`, definitions, collector,
        );
        if (inline && field.acceptsBooleanBlock) {
          // 判断积木决定「如果」有多宽：换一块更长的判断，积木跟着变长，右边留白固定。
          rect.w = Math.max(rect.w, child.width);
          width = Math.max(width, inline[0] + rect.w + INLINE_RIGHT_PAD);
        }
        rect.h = child.bottom - LAYOUT.GAP - rect.y;
        if (inline && field.name === "degrees") labels.push(["°", inline[0] + inline[1] + 3]);
      }
    }
    if (field.valueType === "expression" || field.acceptsNumberBlock || field.acceptsBooleanBlock) {
      collector.slots.push({ type: "slot", ownerId: node.blockId, field: field.name, ...rect, depth });
    }
    fields.push({ ...field, rect, nestedValue, inlineNumber, inHeader: Boolean(inline) });
    if (!inline) fieldY = rect.y + rect.h + 4;
  }
  let headerH = fieldY - y;
  // 头部一行里的插槽高度也要算进来：嵌进去的判断积木比标题高时，整块头部跟着长。
  for (const field of fields) {
    if (field.inHeader) {
      headerH = Math.max(headerH, field.rect.y - y + field.rect.h + INLINE_SLOT_PAD);
    }
  }

  let bodyBox = null;
  let contentY = y + headerH;
  if (hasBody) {
    const childX = x + LAYOUT.INDENT;
    const childWidth = Math.max(120, fallbackWidth - LAYOUT.INDENT - 4);
    const childStartY = y + headerH + LAYOUT.GAP;
    let childY = childStartY;
    for (const child of bodyStatements(node.body)) {
      const placed = layoutBlock(child, childX, childY, childWidth, depth + 1, node.blockId, definitions, collector);
      childY = placed.bottom;
      width = Math.max(width, LAYOUT.INDENT + placed.width + LAYOUT.BODY_PAD);
    }
    const bodyHeight = Math.max(LAYOUT.BODY_MIN, childY - childStartY);
    contentY = childStartY + bodyHeight;
    bodyBox = {
      x: childX - LAYOUT.BODY_PAD,
      y: y + headerH,
      w: width - LAYOUT.INDENT + LAYOUT.BODY_PAD,
      h: contentY - (y + headerH),
    };
    collector.slots.push({
      type: "body",
      ownerId: node.blockId,
      x: bodyBox.x,
      y: bodyBox.y,
      w: bodyBox.w,
      h: bodyBox.h,
      depth,
    });
  }

  const footY = contentY;
  const capHeight = hasBody || !compact ? LAYOUT.CAP : 0;
  const height = footY + capHeight - y;
  const foot = { x, y: footY, w: width, h: capHeight };
  const header = { x, y, w: width, h: headerH };
  collector.sections[node.blockId] = {
    header,
    bodyBox,
    foot,
  };
  collector.nodes.push({
    blockId: node.blockId,
    kind: node.kind,
    nextKind: node.next?.kind,
    depth,
    ownerId,
    group: collector.group,
    outputType: definition.outputType,
    rect: { x, y, w: width, h: height },
    layer: "block",
    order,
    visible: true,
    isContainer: hasBody,
    parentBlockId,
    fields,
    labels,
    inputs: node.inputs,
    hasBodyChildren: Boolean(node.body?.length),
    portMarks: ports.map((port) => ({ portType: port.portType })),
    unknown: false,
  });
  collector.blocks.push({
    node,
    def: definition,
    depth,
    x,
    y,
    w: width,
    h: height,
    headerH,
    fields,
    bodyArea: bodyBox,
    unknown: false,
  });
  if (hasNext) {
    collector.slots.push({
      type: "next",
      ownerId: node.blockId,
      x,
      y: y + height - 4,
      w: width,
      h: 14,
      depth,
    });
  }
  return { bottom: y + height + LAYOUT.GAP, width };
}

/**
 * 最深可见命中：先取 node.rect 内的最深节点，再按区域细化。
 * @param {any} layout
 * @param {{x:number,y:number}} point
 */
export function pickNode(layout, point) {
  const candidates = (layout?.nodes || []).filter(
    (node) =>
      node.visible &&
      point.x >= node.rect.x &&
      point.x <= node.rect.x + node.rect.w &&
      point.y >= node.rect.y &&
      point.y <= node.rect.y + node.rect.h,
  );
  if (candidates.length === 0) {
    return null;
  }
  candidates.sort((a, b) => {
    if (a.group !== b.group) {
      return b.group - a.group;
    }
    if (b.depth !== a.depth) {
      return b.depth - a.depth;
    }
    if (b.order !== a.order) {
      return b.order - a.order;
    }
    return 0;
  });
  return candidates[0];
}
