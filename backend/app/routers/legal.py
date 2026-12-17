from fastapi import APIRouter

from ..config import get_settings
from ..schemas import LegalOut

router = APIRouter(prefix="/legal", tags=["legal"])


@router.get("/current", response_model=LegalOut)
def current_legal():
    """Public. The app shows these versions on the consent gate and echoes them back on /auth/register."""
    s = get_settings()
    return LegalOut(
        terms_version=s.terms_version, privacy_version=s.privacy_version,
        terms_url=s.terms_url, privacy_url=s.privacy_url,
        data_we_collect=[
            "A random anonymous user ID",
            "Fingerprints of your photos/videos (hashes, size, dimensions, folder label, date) - never the photos themselves",
            "Scan statistics (counts, space recovered)",
            "Your consent record (policy versions + time)",
        ],
        data_we_never_collect=[
            "Photos, videos, thumbnails or file contents",
            "File names or full file paths",
            "Name, e-mail, phone number, contacts or location",
            "Advertising IDs or hardware identifiers",
        ],
    )
