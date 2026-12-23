import { useEffect } from "react";

function meta(name: string) {
  let item = document.querySelector<HTMLMetaElement>(`meta[name="${name}"]`);
  if (!item) {
    item = document.createElement("meta");
    item.name = name;
    document.head.appendChild(item);
  }
  return item;
}

/** Only public landing/privacy pages opt into indexing. */
export function usePublicSeo(title: string, description: string) {
  useEffect(() => {
    const previousTitle = document.title;
    const robots = meta("robots");
    const oldRobots = robots.content;
    const descriptionMeta = meta("description");
    const oldDescription = descriptionMeta.content;
    document.title = title;
    robots.content = "index, follow";
    descriptionMeta.content = description;
    return () => {
      document.title = previousTitle;
      robots.content = oldRobots || "noindex, nofollow";
      descriptionMeta.content = oldDescription;
    };
  }, [title, description]);
}
