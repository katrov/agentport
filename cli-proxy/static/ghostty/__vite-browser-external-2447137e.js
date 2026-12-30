// Заглушка для браузерной ветки ghostty-web 0.4.0: пакет пытается
// динамически импортировать этот модуль ради Node-загрузки WASM и, не
// найдя его, получает лишний 404 перед fallback на fetch().
export function readFile() {
  throw new Error("readFile is unavailable in the browser");
}
