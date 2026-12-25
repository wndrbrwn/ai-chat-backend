import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import Icon from "./Icon";

type Props = { doc: api.Doc; onClose: () => void };

export default function DocViewer({ doc, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    // showModal로 열어야 Esc 닫기와 포커스 가두기를 브라우저가 처리한다
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  useEffect(() => {
    let ignore = false;
    api
      .getDocumentText(doc)
      .then((t) => !ignore && setText(t))
      .catch((e) => !ignore && setError(api.errorMessage(e)));
    return () => {
      ignore = true;
    };
  }, [doc]);

  return (
    <dialog
      ref={ref}
      className="viewer"
      aria-labelledby="viewer-title"
      onCancel={onClose}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="viewer-body">
        <header>
          <h2 id="viewer-title">{doc.title}</h2>
          <button className="ghost" aria-label="닫기" onClick={onClose}>
            <Icon name="close" />
          </button>
        </header>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : (
          <pre tabIndex={0}>{text || "불러오는 중…"}</pre>
        )}
      </div>
    </dialog>
  );
}
