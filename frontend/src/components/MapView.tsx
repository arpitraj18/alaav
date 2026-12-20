import L from "leaflet";
import { useEffect, useRef } from "react";
import type { Place } from "../types";

/**
 * What a pin means decides how it is drawn (see the "Map pins" section of app.css).
 * Cases go from cold to warm as help reaches them:
 *   waiting  nobody has it yet            cold ring, pulsing
 *   asked    offered to volunteers        cold ring with a dot
 *   coming   a volunteer is on the way    warm ring
 *   helped   a volunteer is there, or it ended with help   warm dot
 *   ended    closed without help          grey dot
 */
export type PinKind =
  | "waiting"
  | "asked"
  | "coming"
  | "helped"
  | "ended"
  | "volunteer"
  | "volunteer-busy"
  | "me"
  | "place";

export interface Pin {
  id: string;
  at: Place;
  kind: PinKind;
  urgent?: boolean;
  selected?: boolean;
  title?: string;
}

interface Props {
  centre: Place;
  zoom?: number;
  pins: Pin[];
  /** Lines between pairs of places, e.g. a volunteer and the case they hold. */
  links?: [Place, Place][];
  /** Called when the map itself is tapped. */
  onPick?: (place: Place) => void;
  onPinClick?: (id: string) => void;
  /** Change this value to move the view back to `centre`. */
  recentreOn?: unknown;
  label: string;
}

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CREDIT =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';

function look(pin: Pin): string {
  return `pin pin-${pin.kind}${pin.urgent ? " is-urgent" : ""}${pin.selected ? " is-selected" : ""}`;
}

export function MapView(props: Props) {
  const holder = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef(new Map<string, { marker: L.Marker; look: string }>());
  const lines = useRef<L.LayerGroup | null>(null);

  // Leaflet handlers are attached once; these refs let them call the latest props.
  const onPick = useRef(props.onPick);
  const onPinClick = useRef(props.onPinClick);
  onPick.current = props.onPick;
  onPinClick.current = props.onPinClick;

  useEffect(() => {
    if (!holder.current) return;
    const created = L.map(holder.current).setView(props.centre, props.zoom ?? 15);
    L.tileLayer(TILES, { maxZoom: 19, attribution: CREDIT }).addTo(created);
    created.attributionControl.setPrefix(false);
    created.on("click", (event) => onPick.current?.([event.latlng.lat, event.latlng.lng]));
    lines.current = L.layerGroup().addTo(created);
    map.current = created;
    const known = markers.current;
    return () => {
      created.remove();
      known.clear();
      map.current = null;
    };
    // The map is created once. Later changes arrive through the effects below.
  }, []);

  useEffect(() => {
    map.current?.setView(props.centre);
    // Deliberately not on every change of `centre`: the person may have panned away.
  }, [props.recentreOn]);

  // Update pins in place instead of redrawing them all, so a pulsing pin keeps
  // its rhythm when something else on the map moves.
  useEffect(() => {
    if (!map.current) return;
    const known = markers.current;
    const wanted = new Set(props.pins.map((pin) => pin.id));

    for (const [id, entry] of known) {
      if (!wanted.has(id)) {
        entry.marker.remove();
        known.delete(id);
      }
    }
    for (const pin of props.pins) {
      const wantedLook = look(pin);
      const icon = () =>
        L.divIcon({
          className: "",
          html: `<span class="${wantedLook}"></span>`,
          iconSize: [32, 32],
          iconAnchor: [16, 16],
        });
      const entry = known.get(pin.id);
      if (!entry) {
        const marker = L.marker(pin.at, { icon: icon(), title: pin.title, keyboard: false });
        marker.on("click", () => onPinClick.current?.(pin.id));
        marker.addTo(map.current);
        known.set(pin.id, { marker, look: wantedLook });
        continue;
      }
      entry.marker.setLatLng(pin.at);
      if (entry.look !== wantedLook) {
        entry.marker.setIcon(icon());
        entry.look = wantedLook;
      }
    }
  }, [props.pins]);

  useEffect(() => {
    lines.current?.clearLayers();
    for (const [from, to] of props.links ?? []) {
      L.polyline([from, to], { className: "map-link", interactive: false }).addTo(lines.current!);
    }
  }, [props.links]);

  return <div ref={holder} className="map" role="application" aria-label={props.label} />;
}
