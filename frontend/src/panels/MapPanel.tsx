import { useEffect } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import markerIcon2x from "leaflet/dist/images/marker-icon-2x.png";
import markerIcon from "leaflet/dist/images/marker-icon.png";
import markerShadow from "leaflet/dist/images/marker-shadow.png";
import { useTelemetrySocket } from "../context/TelemetrySocketProvider";

// Leaflet's default marker icon references image paths that bundlers don't
// resolve automatically; rebuild it from the installed package's own assets.
const defaultIcon = L.icon({
  iconUrl: markerIcon,
  iconRetinaUrl: markerIcon2x,
  shadowUrl: markerShadow,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
});

function RecenterOnDrone({ lat, lon }: { lat: number; lon: number }) {
  const map = useMap();
  useEffect(() => {
    map.setView([lat, lon]);
  }, [lat, lon, map]);
  return null;
}

const FALLBACK_CENTER: [number, number] = [6.6018, 3.3515];

export function MapPanel() {
  const { telemetry, detection } = useTelemetrySocket();
  // No GPS fix means no position message at all — leave the marker off the
  // map rather than inventing coordinates. The existing `dronePosition &&`
  // guards below then handle the no-fix case on their own.
  const dronePosition: [number, number] | null = telemetry?.position
    ? [telemetry.position.lat, telemetry.position.lon]
    : null;

  return (
    <div className="panel panel--map">
      <h3>Map</h3>
      <MapContainer
        center={dronePosition ?? FALLBACK_CENTER}
        zoom={16}
        className="map-panel__container"
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        {dronePosition && (
          <>
            <Marker position={dronePosition} icon={defaultIcon}>
              <Popup>UAV — {telemetry?.mode}</Popup>
            </Marker>
            <RecenterOnDrone lat={dronePosition[0]} lon={dronePosition[1]} />
          </>
        )}

        {detection?.detections.map((item, index) => (
          <Marker key={index} position={[item.gps.lat, item.gps.lon]} icon={defaultIcon}>
            <Popup>
              {item.identity} ({Math.round(item.confidence * 100)}%)
            </Popup>
          </Marker>
        ))}
      </MapContainer>
    </div>
  );
}
