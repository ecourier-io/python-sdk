"""Operations on companies in the current team."""

import builtins

import httpx

from ._reading import read
from ._transport import Transport, segment
from ._writing import filters
from .companies_models import (
    CompanyData,
    CompanyListItemData,
    CreateCompanyData,
    SubmitAuthorisationPdfData,
    UpdateCompanyData,
)
from .enums import Channel
from .pagination import EcourierPaginator


class CompaniesResource:
    """Manage companies and their authorisations."""

    def __init__(self, transport: Transport) -> None:
        """Bind this resource to the client connection pool.

        Args:
            transport: Connection pool owned by the eCourier client.
        """
        self._transport = transport

    def list(
        self,
        *,
        channel: Channel | str | builtins.list[Channel | str] | None = None,
        company_no: str | builtins.list[str] | None = None,
        country: str | builtins.list[str] | None = None,
        name: str | builtins.list[str] | None = None,
        signed: bool | None = None,
        per_page: int = 25,
    ) -> EcourierPaginator[CompanyListItemData]:
        """Return a company paginator. Fetches nothing until iterated or paged.

        Args:
            channel: Limit to companies using these networks.
            company_no: Match one or more registration numbers.
            country: Filter by countries of registration.
            name: Filter on legal name.
            signed: Select companies by agreement signing status.
            per_page: Results per page, from 1 to 100.
        """
        query = filters(
            per_page,
            channel=channel,
            company_no=company_no,
            country=country,
            name=name,
            signed=signed,
        )
        return EcourierPaginator(self._transport, "companies", query, CompanyListItemData)

    def find(self, company: str) -> CompanyData:
        """Return company details, including participants and signing status.

        Args:
            company: The company's eCourier identifier.
        """
        return read(CompanyData, self._transport.send("GET", f"companies/{segment(company)}"))

    def get(self, company: str) -> httpx.Response:
        """Return the raw HTTP response for a company. Read or close the response.

        Args:
            company: The company's eCourier identifier.
        """
        return self._transport.send("GET", f"companies/{segment(company)}", raw=True)

    def create(self, company: CreateCompanyData) -> CompanyData:
        """Register a company and return its CompanyData.

        Args:
            company: Registration details and optional signer.
        """
        return read(
            CompanyData,
            self._transport.send_json("POST", "companies", company, CreateCompanyData),
        )

    def update(self, company: str, data: UpdateCompanyData) -> CompanyData:
        """Update a registered company and return its CompanyData.

        Args:
            company: The company's eCourier identifier.
            data: Changes to the company's registration.
        """
        return read(
            CompanyData,
            self._transport.send_json(
                "PATCH", f"companies/{segment(company)}", data, UpdateCompanyData
            ),
        )

    def submit_authorisation_pdf(
        self, company: str, data: SubmitAuthorisationPdfData
    ) -> CompanyData:
        """Upload a signed agreement in the custom flow and return the updated CompanyData.

        Args:
            company: The company's eCourier identifier.
            data: PDF document and details of the person who signed it.
        """
        files: dict[str, tuple[str | None, bytes | str]] = {
            "pdf": ("authorisation.pdf", data.pdf),
            "signer[first_name]": (None, data.signer.first_name),
            "signer[last_name]": (None, data.signer.last_name),
            "signer[title]": (None, data.signer.title),
        }
        return read(
            CompanyData,
            self._transport.send(
                "POST", f"companies/{segment(company)}/authorisation/pdf", files=files
            ),
        )

    def delete(self, company: str) -> None:
        """Remove the company and return None.

        Args:
            company: The company's eCourier identifier.
        """
        self._transport.send("DELETE", f"companies/{segment(company)}")
