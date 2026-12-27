import { Fragment } from "react";
import styles from "./landing.module.css";

/** A headline whose words can rise one by one, while assistive technology reads the plain sentence. */
export function Headline({ as: Tag = "h2", className, lines }: { as?: "h1" | "h2"; className?: string; lines: string[] }) {
  return (
    <Tag className={className}>
      <span className="sr-only">{lines.join(" ")}</span>
      <span aria-hidden="true">
        {lines.map((line, i) => (
          <Fragment key={line}>
            {i > 0 && <br />}
            {line.split(" ").map((word, j) => (
              <Fragment key={j}>
                {j > 0 && " "}
                <span className={styles.word}><span data-word>{word}</span></span>
              </Fragment>
            ))}
          </Fragment>
        ))}
      </span>
    </Tag>
  );
}
