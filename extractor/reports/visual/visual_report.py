from __future__ import annotations

from importlib import resources
from pathlib import Path

from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.visual.report_app.execution_summary import (
    render_execution_summary_page,
)
from extractor.reports.visual.report_app.layer_summary import (
    render_layer_summary_page,
)
from extractor.reports.visual.report_app.single_extraction_summary import (
    render_single_extraction_summary_page,
)

REPORT_APP_PACKAGE = "extractor.reports.visual.report_app"


class VisualReport:
    def __init__(
        self,
        output_dir: Path | str,
        *,
        record_limit: int = 10,
        run_id: str,
        report_path: Path | None = None,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.run_id = run_id
        self.report_path = report_path or _available_report_path(
            self.output_dir / "visual_report.html",
        )
        self.record_limit = max(1, int(record_limit))

    def write(self, report: ExecutionReport | None = None) -> Path:
        self.report_path.parent.mkdir(parents=True, exist_ok=True)
        self.report_path.write_text(self.render(report), encoding="utf-8")
        return self.report_path

    def write_all(self, report: ExecutionReport) -> tuple[Path, ...]:
        chunks = list(_report_chunks(report, self.record_limit))
        if len(chunks) <= 1:
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text(
                self.render(chunks[0] if chunks else report), encoding="utf-8"
            )
            return (self.report_path,)

        batch_dir = self.output_dir / "visual_report"
        batch_dir.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for index, chunk in enumerate(chunks, start=1):
            path = _available_report_path(
                batch_dir / f"visual_report_part_{index}.html"
            )
            path.write_text(self.render(chunk), encoding="utf-8")
            paths.append(path)
        _safe_unlink(self.report_path)
        return tuple(paths)

    def render(self, report: ExecutionReport | None = None) -> str:
        styles = "\n".join(
            [
                self._asset_text("components.css"),
                self._asset_text("app.css"),
                self._asset_text("execution_summary.css"),
                self._asset_text("single_extraction_summary.css"),
                self._asset_text("layer_summary.css"),
            ]
        )
        page_html = self._render_pages(report)
        script = self._navigation_script()
        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Extractor Visual Report</title>
  <style>{styles}</style>
</head>
<body>
  <main id="app">{page_html}</main>
  <script>{script}</script>
</body>
</html>
"""

    def _asset_text(self, relative_path: str) -> str:
        return (
            resources.files(REPORT_APP_PACKAGE)
            .joinpath(relative_path)
            .read_text(encoding="utf-8")
        )

    def _render_pages(self, report: ExecutionReport | None) -> str:
        execution_page = _page_shell(
            "execution-summary",
            render_execution_summary_page(report),
            is_active=True,
        )
        single_pages = ""
        layer_pages = ""
        if report is not None:
            single_pages = "\n".join(
                _page_shell(
                    f"single-extraction-{index}",
                    render_single_extraction_summary_page(
                        single_extraction,
                        single_extraction_index=index,
                    ),
                )
                for index, single_extraction in enumerate(report.single_extractions)
            )
            layer_pages = "\n".join(
                _page_shell(
                    f"single-extraction-{single_index}-layer-{layer_index}",
                    render_layer_summary_page(
                        layer_report,
                        back_page_id=f"single-extraction-{single_index}",
                    ),
                )
                for single_index, single_extraction in enumerate(
                    report.single_extractions
                )
                for layer_index, layer_report in enumerate(single_extraction.layers)
            )
        return "\n".join([execution_page, single_pages, layer_pages])

    def _navigation_script(self) -> str:
        return """
(() => {
  const pages = Array.from(document.querySelectorAll("[data-page-id]"));
  let openPopup = null;

  function showPage(pageId, panelId = null) {
    pages.forEach((page) => {
      page.hidden = page.dataset.pageId !== pageId;
    });
    const activePage = pages.find((page) => page.dataset.pageId === pageId);
    if (activePage) {
      resetLayerSummaryPage(activePage);
      if (panelId) {
        selectLayerPanel(activePage, panelId);
      }
    }
    window.scrollTo(0, 0);
  }

  function resetLayerSummaryPage(page) {
    const layerPage = page.querySelector("[data-layer-summary-page]");
    if (!layerPage) {
      return;
    }
    layerPage.querySelectorAll("[data-layer-panel-target]").forEach((item) => {
      item.classList.toggle(
        "is-active",
        item.dataset.layerPanelTarget === "layer-summary",
      );
    });
    layerPage.querySelectorAll("[data-layer-panel-id]").forEach((panel) => {
      panel.hidden = panel.dataset.layerPanelId !== "layer-summary";
    });
    const summaryPanel = layerPage.querySelector(
      '[data-layer-panel-id="layer-summary"]',
    );
    if (summaryPanel) {
      const eyebrow = layerPage.querySelector("[data-layer-panel-eyebrow]");
      const title = layerPage.querySelector("[data-layer-panel-title]");
      const duration = layerPage.querySelector("[data-layer-panel-duration]");
      if (eyebrow) {
        eyebrow.textContent = summaryPanel.dataset.panelEyebrow || "";
      }
      if (title) {
        title.textContent = summaryPanel.dataset.panelTitle || "";
      }
      if (duration) {
        duration.textContent = summaryPanel.dataset.panelDuration || "";
      }
    }
  }

  function selectLayerPanel(page, panelId) {
    const layerPage = page.querySelector("[data-layer-summary-page]");
    if (!layerPage) {
      return;
    }
    const selectedPanel = layerPage.querySelector(
      `[data-layer-panel-id="${panelId}"]`,
    );
    if (!selectedPanel) {
      return;
    }
    layerPage.querySelectorAll("[data-layer-panel-target]").forEach((item) => {
      item.classList.toggle("is-active", item.dataset.layerPanelTarget === panelId);
    });
    layerPage.querySelectorAll("[data-layer-panel-id]").forEach((panel) => {
      panel.hidden = panel.dataset.layerPanelId !== panelId;
    });
    const eyebrow = layerPage.querySelector("[data-layer-panel-eyebrow]");
    const title = layerPage.querySelector("[data-layer-panel-title]");
    const duration = layerPage.querySelector("[data-layer-panel-duration]");
    if (eyebrow) {
      eyebrow.textContent = selectedPanel.dataset.panelEyebrow || "";
    }
    if (title) {
      title.textContent = selectedPanel.dataset.panelTitle || "";
    }
    if (duration) {
      duration.textContent = selectedPanel.dataset.panelDuration || "";
    }
  }

  document.addEventListener("click", (event) => {
    const popupOpenTarget = event.target.closest("[data-popup-open]");
    if (popupOpenTarget) {
      const popup = document.querySelector(
        `[data-popup-panel="${popupOpenTarget.dataset.popupOpen}"]`,
      );
      if (popup) {
        if (openPopup) {
          openPopup.hidden = true;
        }
        if (popup.parentElement !== document.body) {
          document.body.appendChild(popup);
        }
        popup.hidden = false;
        openPopup = popup;
      }
      return;
    }

    const popupCloseTarget = event.target.closest("[data-popup-close]");
    if (popupCloseTarget) {
      const popup = popupCloseTarget.closest("[data-popup-panel]");
      if (popup) {
        popup.hidden = true;
        if (openPopup === popup) {
          openPopup = null;
        }
      }
      return;
    }

    const popupOverlay = event.target.matches("[data-popup-panel]")
      ? event.target
      : null;
    if (popupOverlay) {
      popupOverlay.hidden = true;
      if (openPopup === popupOverlay) {
        openPopup = null;
      }
      return;
    }

    const showMoreButton = event.target.closest("[data-show-more-blocks]");
    if (showMoreButton) {
      const previewPage = showMoreButton.closest(".document-preview-page");
      const showMoreWrap = showMoreButton.closest("[data-show-more-wrap]");
      if (previewPage) {
        previewPage.querySelectorAll(".is-show-more-block[hidden]").forEach((block) => {
          block.hidden = false;
        });
      }
      if (showMoreWrap) {
        showMoreWrap.remove();
      }
      return;
    }

    const layerSelector = event.target.closest("[data-layer-panel-target]");
    if (layerSelector) {
      const layerPage = layerSelector.closest("[data-layer-summary-page]");
      if (!layerPage) {
        return;
      }
      const panelId = layerSelector.dataset.layerPanelTarget;
      const selectedPanel = layerPage.querySelector(
        `[data-layer-panel-id="${panelId}"]`,
      );
      layerPage.querySelectorAll("[data-layer-panel-target]").forEach((item) => {
        item.classList.toggle("is-active", item === layerSelector);
      });
      layerPage.querySelectorAll("[data-layer-panel-id]").forEach((panel) => {
        panel.hidden = panel.dataset.layerPanelId !== panelId;
      });
      if (selectedPanel) {
        const eyebrow = layerPage.querySelector("[data-layer-panel-eyebrow]");
        const title = layerPage.querySelector("[data-layer-panel-title]");
        const duration = layerPage.querySelector("[data-layer-panel-duration]");
        if (eyebrow) {
          eyebrow.textContent = selectedPanel.dataset.panelEyebrow || "";
        }
        if (title) {
          title.textContent = selectedPanel.dataset.panelTitle || "";
        }
        if (duration) {
          duration.textContent = selectedPanel.dataset.panelDuration || "";
        }
      }
      return;
    }

    const candidateFieldToggle = event.target.closest("[data-candidate-field-toggle]");
    if (
      candidateFieldToggle &&
      !event.target.closest("[data-signals-control]") &&
      !event.target.closest("[data-signals-popover]")
    ) {
      const candidateField = candidateFieldToggle.closest("[data-candidate-field]");
      if (candidateField) {
        const wasOpen = candidateField.classList.contains("is-open");
        const container = candidateField.closest(".extract-candidates-visual");
        if (container) {
          container.querySelectorAll("[data-candidate-field]").forEach((field) => {
            field.classList.remove("is-open");
            const fieldBody = field.querySelector(".candidate-field-body");
            if (fieldBody) {
              fieldBody.hidden = true;
            }
          });
        }
        const body = candidateField.querySelector(".candidate-field-body");
        const isOpen = !wasOpen;
        candidateField.classList.toggle("is-open", isOpen);
        if (body) {
          body.hidden = !isOpen;
        }
      }
      return;
    }

    const row = event.target.closest("[data-target-page]");
    if (row) {
      event.preventDefault();
      showPage(row.dataset.targetPage, row.dataset.targetPanel || null);
      return;
    }

    const backButton = event.target.closest("[data-back-page]");
    if (backButton) {
      showPage(backButton.dataset.backPage);
    }
  });

  function positionSignalPopover(control) {
    const popover = control.querySelector("[data-signals-popover]");
    if (!popover) {
      return;
    }
    const rect = control.getBoundingClientRect();
    const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
    const estimatedHeight = Math.min(popover.scrollHeight || 260, 300);
    const spaceBelow = viewportHeight - rect.bottom;
    const spaceAbove = rect.top;
    control.classList.toggle(
      "opens-up",
      spaceAbove > 80 && spaceBelow < estimatedHeight + 120,
    );
  }

  document.addEventListener("mouseenter", (event) => {
    const control = event.target.closest?.("[data-signals-control]");
    if (control) {
      positionSignalPopover(control);
    }
  }, true);

  document.addEventListener("focusin", (event) => {
    const control = event.target.closest?.("[data-signals-control]");
    if (control) {
      positionSignalPopover(control);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && openPopup) {
      openPopup.hidden = true;
      openPopup = null;
    }
    if (
      (event.key === "Enter" || event.key === " ") &&
      event.target.matches("[data-popup-open]")
    ) {
      event.preventDefault();
      event.target.click();
    }
  });
})();
"""


def _page_shell(page_id: str, content: str, *, is_active: bool = False) -> str:
    hidden = "" if is_active else " hidden"
    return f"""<section class="app-page" data-page-id="{page_id}"{hidden}>
{content}
</section>"""


def _report_chunks(
    report: ExecutionReport,
    limit: int,
) -> tuple[ExecutionReport, ...]:
    records = report.single_extractions
    if not records:
        return (report,)
    chunks: list[ExecutionReport] = []
    for start in range(0, len(records), limit):
        chunk = ExecutionReport()
        chunk.set_workbook_path(report.workbook_path)
        for single_extraction in records[start : start + limit]:
            chunk.add_single_extraction_report(single_extraction)
        chunks.append(chunk)
    return tuple(chunks)


def _available_report_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(2, 1000):
        candidate = path.with_name(f"{stem}_{index}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not create a unique visual report path for {path}.")


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except PermissionError:
        pass
