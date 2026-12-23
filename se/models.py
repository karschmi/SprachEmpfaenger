"""The Whisper models the settings window offers: catalogue, download, disk usage.

Weights are not bundled with the app - they are fetched from the Hugging Face Hub the
first time a model is actually used, into MODELS_DIR. That keeps the installer small and
lets each machine pick a model that suits it, at the cost of one download.

Everything here takes an explicit cache_dir=MODELS_DIR rather than relying on the
ambient Hugging Face cache, so "models on disk" means exactly one folder: the one the
settings window counts and the uninstaller offers to delete.
"""

import huggingface_hub
from faster_whisper.utils import _MODELS, download_model

from se.paths import MODELS_DIR

# The files a CTranslate2 Whisper model actually needs. Copied from faster_whisper's own
# download_model, so we fetch the same set it would and don't pull a second copy of the
# weights in another format.
_ALLOW_PATTERNS = [
    "config.json",
    "preprocessor_config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.*",
]


class Model:
    """One row in the settings window's model table.

    `size_mb` is the approximate download, shown before committing to it - the real total
    only becomes known once the Hub has been asked, which is too late to be a warning.
    `multilingual=False` marks the English-only models, which must be hidden when the
    user dictates German: they do not merely do it badly, they transliterate it into
    English nonsense.
    """

    def __init__(self, name: str, label: str, size_mb: int, speed: str,
                 multilingual: bool, recommended: bool = False):
        self.name = name
        self.label = label
        self.size_mb = size_mb
        self.speed = speed
        self.multilingual = multilingual
        self.recommended = recommended

    @property
    def repo_id(self) -> str:
        return _MODELS[self.name]

    @property
    def size_label(self) -> str:
        return f"ca. {self.size_mb / 1000:.1f} GB" if self.size_mb >= 1000 \
            else f"ca. {self.size_mb} MB"


# Curated rather than faster_whisper.available_models(): that list includes superseded
# large-v1/v2 builds and duplicate aliases, which is a worse menu than no menu.
CATALOG: list[Model] = [
    Model("tiny", "Winzig", 75, "sehr schnell, ungenau", True),
    Model("base", "Klein", 145, "schnell", True),
    Model("small", "Mittel", 490, "guter Kompromiss", True, recommended=True),
    Model("medium", "Groß", 1500, "langsam, sehr genau", True),
    Model("large-v3-turbo", "Sehr groß", 1600, "am genauesten, braucht Geduld", True),
    Model("distil-small.en", "Mittel (nur Englisch)", 335, "schnell", False),
    Model("distil-medium.en", "Groß (nur Englisch)", 790, "genau", False),
]

_BY_NAME = {model.name: model for model in CATALOG}


def get(name: str) -> Model | None:
    return _BY_NAME.get(name)


def for_language(language: str | None) -> list[Model]:
    """The models worth offering for a dictation language.

    Hides the English-only models unless the user actually dictates English.
    """
    if language == "en":
        return list(CATALOG)
    return [model for model in CATALOG if model.multilingual]


def is_installed(name: str) -> bool:
    """True if the model is already on disk and usable offline."""
    try:
        download_model(name, local_files_only=True, cache_dir=str(MODELS_DIR))
        return True
    except Exception:
        return False


class _Progress:
    """Duck-typed stand-in for tqdm, handed to snapshot_download as tqdm_class.

    huggingface_hub creates two of these - a transfer bar and a reconstruct bar - sums
    every file's byte total onto their `total`, then drives one of them with update().
    Which one it drives is an implementation detail, so the reporter takes the furthest
    along of the two rather than guessing.

    Deliberately *not* a subclass of huggingface_hub's tqdm: that path forces
    `disable=True` whenever there is no TTY (always, in a windowed app), and a disabled
    tqdm swallows update() before it reaches us. A foreign class is instantiated as
    cls(**kwargs) and left alone - see huggingface_hub/utils/tqdm.py:337.
    """

    def __init__(self, reporter, **kwargs):
        self._reporter = reporter
        self.total = kwargs.get("total") or 0
        self.n = kwargs.get("initial") or 0
        # Xet's progress reporting reads bar.format_dict as a mapping to pull a transfer
        # rate out of it. The catch-all __getattr__ below would hand it a function and it
        # would raise inside a download thread, so answer it properly.
        self.format_dict: dict = {}
        reporter.attach(self)

    def update(self, n: int | float | None = 1) -> None:
        self.n += n or 0
        self._reporter.report()

    def refresh(self) -> None:
        self._reporter.report()

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        pass

    def __getattr__(self, _name):
        # tqdm has a wide surface (set_description, set_postfix_str, reset, display...).
        # Anything we have not implemented is cosmetic, so absorb the call rather than
        # crash a download over a progress bar.
        return lambda *_a, **_kw: None


class _Reporter:
    """Aggregates the progress bars into one (downloaded, total) callback.

    The bars' `total` grows as each file's size is learned, so a naive done/total jumps
    to 100% the moment a small config file finishes and then falls back. The catalogue's
    approximate size is used as a floor for the denominator until the real total exceeds
    it, which keeps the percentage monotonic and roughly honest from the first update.
    """

    def __init__(self, on_progress, expected_bytes: int = 0):
        self._on_progress = on_progress
        self._expected = expected_bytes
        self._bars: list[_Progress] = []

    def bar_class(self):
        reporter = self

        def make(**kwargs):
            return _Progress(reporter, **kwargs)

        return make

    def attach(self, bar: _Progress) -> None:
        self._bars.append(bar)

    def report(self) -> None:
        if self._on_progress is None or not self._bars:
            return
        # Only one of the two bars is actually driven, and which one is an internal
        # detail of huggingface_hub - so take the furthest along.
        done = max(bar.n for bar in self._bars)
        total = max([bar.total for bar in self._bars] + [self._expected])
        if total:
            self._on_progress(int(min(done, total)), int(total))


def download(name: str, on_progress=None) -> str:
    """Fetches a model into MODELS_DIR and returns its local path.

    on_progress(downloaded_bytes, total_bytes) is called from the download threads, so a
    GUI callback must hand the numbers to the Tk thread rather than touch widgets.
    """
    model = get(name)
    repo_id = model.repo_id if model else name
    reporter = _Reporter(on_progress, model.size_mb * 1_000_000 if model else 0)
    return huggingface_hub.snapshot_download(
        repo_id,
        cache_dir=str(MODELS_DIR),
        allow_patterns=_ALLOW_PATTERNS,
        tqdm_class=reporter.bar_class(),
    )


def _cache():
    return huggingface_hub.scan_cache_dir(MODELS_DIR)


def installed() -> list[tuple[str, int]]:
    """(model name or repo id, bytes on disk) for every Whisper model in MODELS_DIR.

    Reports the catalogue name where the repo is one we offer, so the table can line the
    two up; anything else - a hand-picked repo id from settings.json - is listed as-is.
    """
    by_repo = {model.repo_id: model.name for model in CATALOG}
    rows = []
    try:
        for repo in _cache().repos:
            if "whisper" not in repo.repo_id.lower():
                continue
            rows.append((by_repo.get(repo.repo_id, repo.repo_id), repo.size_on_disk))
    except Exception as e:
        print(f"[warn] could not scan {MODELS_DIR}: {e}")
    return sorted(rows)


def total_size() -> int:
    return sum(size for _name, size in installed())


def delete(name: str) -> int:
    """Removes a model's weights from disk and returns the bytes freed."""
    model = get(name)
    repo_id = model.repo_id if model else name
    cache = _cache()
    hashes = [
        revision.commit_hash
        for repo in cache.repos
        if repo.repo_id == repo_id
        for revision in repo.revisions
    ]
    if not hashes:
        return 0
    strategy = cache.delete_revisions(*hashes)
    freed = strategy.expected_freed_size
    strategy.execute()
    return freed


def size_label(num_bytes: int) -> str:
    """Bytes as something a person reads, in German decimal notation."""
    if num_bytes >= 1_000_000_000:
        return f"{num_bytes / 1_000_000_000:.1f} GB".replace(".", ",")
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.0f} MB"
    return f"{num_bytes / 1000:.0f} kB"
