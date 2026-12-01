import { _t } from "@web/core/l10n/translation";

function waitForRetry(message, reload = false) {
    return new Promise((resolve) => {
        const panel = document.createElement("section");
        panel.id = "single-ticket-tab-blocked";
        panel.setAttribute("role", "alert");
        Object.assign(panel.style, {
            position: "fixed", inset: "0", zIndex: "2147483647", background: "#f6f7fa",
            display: "flex", flexDirection: "column", alignItems: "center",
            justifyContent: "center", gap: "20px", padding: "32px", textAlign: "center",
        });
        const title = document.createElement("h2");
        title.textContent = _t("Una sola pestaña por caja");
        const explanation = document.createElement("p");
        explanation.textContent = message;
        const retry = document.createElement("button");
        retry.className = "btn btn-primary btn-lg";
        retry.textContent = _t("Reintentar");
        retry.addEventListener("click", () => {
            if (reload) { window.location.reload(); return; }
            panel.remove(); resolve();
        }, { once: true });
        panel.append(title, explanation, retry);
        document.body.append(panel);
    });
}

// Browser-managed lock: no timeout/lease can allow two editable tabs after suspension.
const reservations = new Map();

export function acquireSingleTicketTab(key) {
    if (!reservations.has(key)) reservations.set(key, reserveTab(key));
    return reservations.get(key);
}

async function reserveTab(key) {
    for (;;) {
        if (!navigator.locks?.request) {
            await waitForRetry(_t("Para usar Un ticket activo, abre esta caja con HTTPS en un navegador actualizado. Después, recarga la página."));
            continue;
        }
        let acquired;
        try {
            acquired = await new Promise((resolve, reject) => {
                navigator.locks.request(key, { ifAvailable: true }, (lock) => {
                    if (!lock) {
                        resolve(false);
                        return;
                    }
                    return new Promise((release) => {
                        window.addEventListener("pagehide", release, { once: true });
                        window.addEventListener("pageshow", (event) => {
                            if (event.persisted) window.location.reload();
                        });
                        resolve(true);
                    });
                }).catch(reject);
            });
        } catch {
            await waitForRetry(_t("No se pudo reservar esta caja en el navegador. Recarga la página con HTTPS y comprueba que el navegador permita el almacenamiento del sitio."));
            continue;
        }
        if (acquired) return;
        await waitForRetry(_t("Esta caja ya está abierta en otra pestaña de este navegador. Continúa allí o cierra esa pestaña y pulsa Reintentar. El ticket pendiente se conservará."), true);
    }
}
