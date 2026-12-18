import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { buildNetworkElements, buildNetworkMetrics, CommentNetworkGraph, computeNodeMetrics } from "./CommentNetworkGraph";
import type { CommentNetwork } from "./types";

const network: CommentNetwork = {
  network_id: "network-1",
  status: "succeeded",
  graph_type: "comment_reply_author_network",
  directed: true,
  summary: { node_count: 3, edge_count: 1 },
  nodes: [
    { node_key: "author-a", node_type: "author", label: "작성자 A", comment_count: 2, hate_speech_count: 1, hate_speech_ratio: 0.5, metrics: { degree: 2, in_degree: 1, out_degree: 1 } },
    { node_key: "author-b", node_type: "author", label: "작성자 B", comment_count: 1, hate_speech_count: 0, hate_speech_ratio: 0, metrics: { degree: 1, in_degree: 1, out_degree: 0 } },
    { node_key: "isolated", node_type: "author", label: "고립 작성자", comment_count: 1, hate_speech_count: 0, hate_speech_ratio: 0, metrics: { degree: 0, in_degree: 0, out_degree: 0 } },
  ],
  edges: [
    { source_node_key: "author-a", target_node_key: "author-b", edge_type: "reply_to", weight: 1, is_hate_speech: true },
  ],
};

describe("comment network graph", () => {
  it("shows connected nodes first and preserves directed risk edges", () => {
    const elements = buildNetworkElements(network, false);
    const nodes = elements.filter((element) => element.group === "nodes");
    const edges = elements.filter((element) => element.group === "edges");

    expect(nodes).toHaveLength(2);
    expect(nodes.find((element) => element.data.id === "author-a")?.classes).not.toContain("risk"); // authors are never colored
    expect(edges).toHaveLength(1);
    expect(edges[0].data).toMatchObject({ source: "author-a", target: "author-b" });
    expect(edges[0].classes).toBe("risk");
  });

  it("can include isolated authors", () => {
    const nodes = buildNetworkElements(network, true).filter((element) => element.group === "nodes");
    expect(nodes).toHaveLength(3);
  });

  it("aggregates repeated reply edges and exposes network metrics", () => {
    const repeated = { ...network, edges: [...network.edges, { ...network.edges[0], is_hate_speech: false }] };
    const edges = buildNetworkElements(repeated, false).filter((element) => element.group === "edges");
    const metrics = buildNetworkMetrics(repeated);

    expect(edges).toHaveLength(1);
    expect(edges[0].data.edgeDetails).toMatchObject({ frequency: 2, hateCount: 1, hateRatio: 0.5 });
    expect(metrics).toMatchObject({ nodeCount: 3, edgeCount: 1, replyCount: 2, connectedNodes: 2, isolatedNodes: 1, hateNodes: 1, hateEdges: 1 });
    expect(metrics.density).toBeCloseTo(1 / 6 * 100);
    expect(metrics.averageDegree).toBeCloseTo(2 / 3);
    expect(metrics.averageStrength).toBeCloseTo(4 / 3);
  });

  it("separates degree (distinct partners) from strength (reply counts) and drops self-replies", () => {
    const selfReply = { source_node_key: "isolated", target_node_key: "isolated", edge_type: "reply_to", weight: 1, is_hate_speech: false };
    const repeated = { ...network, edges: [...network.edges, { ...network.edges[0], is_hate_speech: false }, selfReply] };
    const values = computeNodeMetrics(repeated);
    const metrics = buildNetworkMetrics(repeated);

    expect(values.get("author-a")).toEqual({ inDegree: 0, outDegree: 1, degree: 1, inStrength: 0, outStrength: 2, strength: 2 });
    expect(values.get("author-b")).toEqual({ inDegree: 1, outDegree: 0, degree: 1, inStrength: 2, outStrength: 0, strength: 2 });
    expect(values.get("isolated")?.degree).toBe(0);
    expect(metrics).toMatchObject({ edgeCount: 1, replyCount: 2, selfReplyCount: 1, connectedNodes: 2, isolatedNodes: 1 });
    expect(metrics.averageDegree).toBeCloseTo(2 * (metrics.nodeCount - 1) * metrics.density / 100);
  });

  it("renders an explicit empty state without a browser canvas", () => {
    const html = renderToStaticMarkup(<CommentNetworkGraph network={{ ...network, nodes: [], edges: [] }} />);
    expect(html).toContain("답글 관계를 그릴 수 없습니다");
  });
});
