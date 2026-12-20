import { useRoute } from "./lib/hooks";
import { Board } from "./pages/Board";
import { Home } from "./pages/Home";
import { Proof } from "./pages/Proof";
import { Report } from "./pages/Report";
import { Track } from "./pages/Track";
import { Volunteer } from "./pages/Volunteer";

/**
 * Which screen to show, from the part of the address after "#/".
 *
 * The address uses "#" so the site works on any static host with no rewrite
 * rules: the host only ever serves index.html.
 */
export default function App() {
  const [page, first, second] = useRoute();
  switch (page) {
    case "report":
      return <Report />;
    case "track":
      return first ? <Track token={first} joined={second === "joined"} /> : <Home />;
    case "volunteer":
      return <Volunteer />;
    case "board":
      return <Board />;
    case "proof":
      return <Proof />;
    default:
      return <Home />;
  }
}
