"""Companies, their participants, and signing agreements."""

from dataclasses import dataclass, field
from datetime import datetime
from types import EllipsisType

from ._writing import UNDEFINED
from .enums import Channel, IdentifierScheme, Mode


@dataclass(frozen=True, kw_only=True)
class CompanyAuthorisationSignerData:
    """Person authorised to sign on behalf of a company."""

    first_name: str
    """Signer's given name, up to 255 characters."""
    last_name: str
    """Signer's family name, up to 255 characters."""
    title: str
    """Signer's position at the company, up to 255 characters."""


@dataclass(frozen=True, kw_only=True)
class CompanyAuthorisationData:
    """Signing details of a company's authorisation agreement."""

    signed: bool
    """Whether signing completion has been recorded."""
    sign_url: str | None
    """Link to the unsigned agreement."""
    redirect_url: str | None
    """Destination after signing."""
    signer: CompanyAuthorisationSignerData
    """Person named on the agreement."""


@dataclass(frozen=True, kw_only=True)
class CompanyParticipantData:
    """Participant registered to a company."""

    id: str
    """Participant identifier within eCourier."""
    full_identifier: str
    """Qualified electronic address."""
    scheme: IdentifierScheme | str
    """Scheme used to interpret the identifier."""
    scheme_icd: str
    """International code designator of the scheme."""
    identifier: str
    """Electronic address without the scheme."""
    channels: list[Channel | str]
    """Networks enabled for this participant."""


@dataclass(frozen=True, kw_only=True)
class CompanyData:
    """Company details including its agreement and registered participants."""

    id: str
    """Unique identifier assigned by eCourier."""
    name: str
    """Registered legal name."""
    mode: Mode | str
    """Environment containing this company."""
    company_no: str
    """Company registration number."""
    created_at: datetime
    """Time at which the company was created."""
    updated_at: datetime
    """Time of the most recent update."""
    country: str
    """Country of registration."""
    authorisation: CompanyAuthorisationData | None
    """Signing agreement, when one exists."""
    participants: list[CompanyParticipantData]
    """Electronic addresses registered for this company."""
    web_url: str
    """Link to the company's page in the portal."""


@dataclass(frozen=True, kw_only=True)
class CompanyListItemData:
    """Company summary returned in a page of results."""

    id: str
    """Unique identifier assigned by eCourier."""
    name: str
    """Legal name of the company."""
    country: str
    """Country of registration."""
    company_no: str
    """Registration number in that country."""
    web_url: str
    """Link to the company in the portal."""


@dataclass(frozen=True, kw_only=True)
class CreateCompanyData:
    """Register a company and optionally initiate the signing process."""

    name: str
    """Legal name, up to 255 characters."""
    country: str
    """Two-letter country of registration."""
    company_no: str
    """Registration number, up to 255 characters."""
    signer: CompanyAuthorisationSignerData | None | EllipsisType = UNDEFINED
    """Person signing in the standard onboarding flow."""
    redirect_url: str | None | EllipsisType = UNDEFINED
    """Destination after signing, up to 2048 characters."""


@dataclass(frozen=True, kw_only=True)
class UpdateCompanyData:
    """Change the registered name shown for a company."""

    name: str
    """Updated legal name, up to 255 characters."""


@dataclass(frozen=True, kw_only=True)
class SubmitAuthorisationPdfData:
    """Submit an agreement signed outside the standard signing flow."""

    # A megabyte of bytes says nothing in a log line, so repr() leaves the document out.
    pdf: bytes = field(repr=False)
    """Signed PDF contents, up to 1 MB."""
    signer: CompanyAuthorisationSignerData
    """Person who signed the attached agreement."""
