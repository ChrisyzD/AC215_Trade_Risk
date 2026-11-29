import type { Meta } from "./types";

/** Businesses to start from: each was run on real news and draws stories, and together they show what the news
 *  stream covers (importers and an exporter, four regions, trade policy and physical disruptions). The first is the
 *  API's worked example. */
export type Preset = { label: string; text: string };

const MORE: Preset[] = [
  { label: "Energy importer, Japan", text: "We import LNG and crude oil from Qatar and Saudi Arabia into Japan." },
  { label: "Grain exporter, Brazil", text: "We export soybeans and corn from Brazil to China." },
  { label: "Solar installer, Germany", text: "Small German company, we buy solar panels and lithium batteries from China." },
];

export function presets(meta: Meta): Preset[] {
  return [{ label: "Auto parts distributor, US", text: `${meta.example.text} Next order ${meta.example.order_text}.` }, ...MORE];
}
