"""Companies, their participants, and signing agreements."""

from dataclasses import dataclass, field
from datetime import datetime

from ._writing import UNDEFINED, Undefined
from .enums import Channel, IdentifierScheme, Mode


@dataclass(frozen=True, kw_only=True)
class CompanyAuthorisationSignerData:
    """The person who signs, or signed, a company's authorisation agreement.

    It is read from a company, and passed when a company is created or a signed PDF is submitted.
    """

    first_name: str
    """The signer's first name. At most 255 characters."""
    last_name: str
    """The signer's last name. At most 255 characters."""
    title: str
    """The signer's job title. At most 255 characters."""


@dataclass(frozen=True, kw_only=True)
class CompanyAuthorisationData:
    """A company's authorisation agreement."""

    signed: bool
    """Whether signing completion has been recorded, through eCourier or a signed PDF upload.

    Required for new participant creation; does not indicate staff review approval.
    """
    sign_url: str | None
    """Present when the agreement is not yet signed; None once signed.

    In the standard signing flow, direct the customer to this URL.
    """
    redirect_url: str | None
    """URL the signer is redirected to once signed.

    None when the default confirmation page is used.
    """
    signer: CompanyAuthorisationSignerData
    """The person who signs (or signed) the authorisation agreement."""


@dataclass(frozen=True, kw_only=True)
class CompanyParticipantData:
    """A participant registered for a company."""

    id: str
    """Unique identifier of the participant."""
    full_identifier: str
    """The scheme and identifier combined into a single ICD-prefixed identifier, such as
    0088:5790000435944.
    """
    scheme: IdentifierScheme | str
    """The participant identifier scheme."""
    scheme_icd: str
    """The ICD code for the scheme, used in Peppol-style actor identifiers, such as 0088."""
    identifier: str
    """The participant identifier."""
    channels: list[Channel | str]
    """The channels this participant is registered on."""


@dataclass(frozen=True, kw_only=True)
class CompanyData:
    """All details of a company, with its authorisation agreement and its participants."""

    id: str
    """Unique identifier of the company."""
    name: str
    """Legal name of the company."""
    mode: Mode | str
    """Whether this is a live or test-mode company."""
    company_no: str
    """Registration number of the company."""
    created_at: datetime
    """When the company was created, in UTC with whole seconds."""
    updated_at: datetime
    """When the company was last updated, in UTC with whole seconds."""
    country: str
    """Country of registration for the company, as an ISO 3166-1 alpha-2 code."""
    authorisation: CompanyAuthorisationData | None
    """The company's authorisation agreement, if one has been created."""
    participants: list[CompanyParticipantData]
    """Participants registered for this company."""
    web_url: str
    """URL to open this company in the eCourier web portal."""


@dataclass(frozen=True, kw_only=True)
class CompanyListItemData:
    """A company as a list of companies has it."""

    id: str
    """Unique identifier of the company."""
    name: str
    """Legal name of the company."""
    country: str
    """Country of registration for the company, as an ISO 3166-1 alpha-2 code."""
    company_no: str
    """Registration number of the company."""
    web_url: str
    """URL to open this company in the eCourier web portal."""


@dataclass(frozen=True, kw_only=True)
class CreateCompanyData:
    """The company to create, with the signer of its authorisation agreement."""

    name: str
    """Legal name of the company. At most 255 characters."""
    country: str
    """Country of registration for the company, as an ISO 3166-1 alpha-2 code, such as DK.

    The API does not accept every country for a new company.
    """
    company_no: str
    """Registration number of the company. At most 255 characters."""
    signer: CompanyAuthorisationSignerData | None | Undefined = UNDEFINED
    """Information about the company's signer.

    Required in the standard signing flow. Optional where the custom signing flow or the
    intermediary flow is enabled for your team.
    """
    redirect_url: str | None | Undefined = UNDEFINED
    """HTTPS URL the signer is redirected to once the authorisation agreement has been signed.

    If omitted, the signer is shown the default eCourier confirmation page. At most 2048
    characters.
    """


@dataclass(frozen=True, kw_only=True)
class UpdateCompanyData:
    """The new name of a company."""

    name: str
    """Legal name of the company. At most 255 characters."""


@dataclass(frozen=True, kw_only=True)
class SubmitAuthorisationPdfData:
    """A signed authorisation agreement and its signer, for the custom signing flow."""

    # A megabyte of bytes says nothing in a log line, so repr() leaves the document out.
    pdf: bytes = field(repr=False)
    """The signed authorisation agreement, as a PDF up to 1 MB."""
    signer: CompanyAuthorisationSignerData
    """The signer's first name, last name and job title, each at most 255 characters."""
