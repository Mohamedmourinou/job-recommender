import { useEffect, useState } from "react";
import AddOffer from "./pages/AddOffer";
import Applications from "./pages/Applications";
import CvPage from "./pages/CvPage";
import OfferPage from "./pages/OfferPage";
import Offers from "./pages/Offers";

// Hash routes: #/, #/o/<id>, #/suivi, #/cv, #/ajouter
function useRoute(): string {
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || "/");
  useEffect(() => {
    const update = () => {
      setRoute(window.location.hash.slice(1) || "/");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}

const NAV = [
  ["/", "Offres"],
  ["/suivi", "Candidatures"],
  ["/cv", "Mon CV"],
  ["/ajouter", "Ajouter une offre"],
];

export default function App() {
  const route = useRoute();
  const offer = route.match(/^\/o\/(.+)$/);

  let page;
  if (offer) page = <OfferPage id={decodeURIComponent(offer[1])} />;
  else if (route === "/suivi") page = <Applications />;
  else if (route === "/cv") page = <CvPage />;
  else if (route === "/ajouter") page = <AddOffer />;
  else page = <Offers />;

  return (
    <>
      <header className="topbar">
        <a className="brand" href="#/">
          <span className="logo">✦</span>
          <span>
            <strong>Assistant de candidatures</strong>
            <small>stages data et IA, classés selon votre CV</small>
          </span>
        </a>
        <nav>
          {NAV.map(([path, label]) => (
            <a key={path} href={`#${path}`} className={route === path || (offer && path === "/") ? "active" : ""}>
              {label}
            </a>
          ))}
        </nav>
      </header>
      <main>{page}</main>
      <footer>
        Offres :{" "}
        <a href="https://www.adzuna.fr" target="_blank" rel="noreferrer">
          Adzuna
        </a>{" "}
        et offres ajoutées à la main. Les lettres sont des brouillons à relire : c'est vous qui postulez.
      </footer>
    </>
  );
}
