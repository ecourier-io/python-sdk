"""Operations on companies in the current team."""

import builtins

import httpx

from ._reading import read
from ._transport import Transport, segment
from ._writing import filters, required, text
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
    """The companies of the authenticated team, and their authorisation agreements.

    A company is a customer you register participants for. See
    https://docs.ecourier.io/documentation/customer-authorisation.
    """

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
        """List companies. No request is made until the returned paginator is used.

        Get a paginated list of companies for the authenticated team and mode. Results are ordered
        by company name (A–Z).

        Args:
            channel: Match companies with a participant on any of the given channels.
            company_no: Exact match on company number.
            country: Match any of the given countries, each an ISO 3166-1 alpha-2 code.
            name: Partial match on company name.
            signed: Whether the authorisation is signed.
            per_page: How many results to return per page, from 1 to 100.

        Returns:
            An EcourierPaginator of CompanyListItemData. Iterate over it for every company, or
            call its page(number) for one page.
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
        """Get all details about a given company.

        Args:
            company: The company ID.

        Returns:
            The company, as CompanyData.
        """
        return read(
            CompanyData, self._transport.send("GET", f"companies/{segment(company, 'company')}")
        )

    def get(self, company: str) -> httpx.Response:
        """Return the HTTP response of find, for a caller who reads the response itself.

        It makes the request that find makes, and raises the same errors for a status. The body of
        the response has not been read: read it or close the response, which holds a connection
        until then.

        Args:
            company: The company ID.

        Returns:
            The httpx.Response with all details about the company.
        """
        return self._transport.send("GET", f"companies/{segment(company, 'company')}", raw=True)

    def create(self, company: CreateCompanyData) -> CompanyData:
        """Create a company and prepare its authorisation agreement for signing.

        In the standard signing flow, provide signer details and direct the customer to
        authorisation.sign_url of the returned company. Wait for authorisation.signed to become
        True before creating participants.

        In the custom signing flow, signer details are optional here and no agreement is created.
        Upload the signed PDF separately for that company, with submit_authorisation_pdf.

        In the intermediary flow, signer details are optional here, no agreement is created, and
        participants can be created as soon as the company exists.

        See Onboarding customers, https://docs.ecourier.io/documentation/customer-authorisation.

        Args:
            company: The company to create, with its signer where the signing flow needs one.

        Returns:
            The created company, as CompanyData.
        """
        return read(
            CompanyData,
            self._transport.send_json("POST", "companies", company, CreateCompanyData, "company"),
        )

    def update(self, company: str, data: UpdateCompanyData) -> CompanyData:
        """Update the name of an existing company.

        Args:
            company: The company ID.
            data: The new legal name of the company.

        Returns:
            The updated company, as CompanyData.
        """
        return read(
            CompanyData,
            self._transport.send_json(
                "PATCH", f"companies/{segment(company, 'company')}", data, UpdateCompanyData, "data"
            ),
        )

    def submit_authorisation_pdf(
        self, company: str, data: SubmitAuthorisationPdfData
    ) -> CompanyData:
        """Submit a signed authorisation PDF for a company.

        For the custom signing flow, where you collect each customer's signed authorisation
        yourself. Upload a pre-signed authorisation PDF for a company. The PDF must be no larger
        than 1 MB, and the signer's first name, last name, and title are sent with it. A successful
        upload marks the authorisation signed while staff review remains pending; participant
        creation can then be requested. File validation does not verify the signature or agreement
        wording. The API answers 422, which raises ValidationError, if an authorisation already
        exists; existing agreements cannot be replaced here.

        See Onboarding customers, https://docs.ecourier.io/documentation/customer-authorisation.

        This endpoint is only available for teams with a Custom Signing Agreement. Please contact
        eCourier if you require this feature.

        Args:
            company: The company ID.
            data: The signed PDF, and the person who signed it.

        Returns:
            The company with its authorisation marked signed, as CompanyData.
        """
        signer = required(data, "data").signer
        files: dict[str, tuple[str | None, bytes | str]] = {
            "pdf": ("authorisation.pdf", data.pdf),
            "signer[first_name]": (None, text(signer.first_name, "data.signer.first_name")),
            "signer[last_name]": (None, text(signer.last_name, "data.signer.last_name")),
            "signer[title]": (None, text(signer.title, "data.signer.title")),
        }
        return read(
            CompanyData,
            self._transport.send(
                "POST", f"companies/{segment(company, 'company')}/authorisation/pdf", files=files
            ),
        )

    def delete(self, company: str) -> None:
        """Soft-delete a company and its child companies.

        Fails when any company in the tree has participants: the API answers 422, which raises
        ValidationError.

        Args:
            company: The company ID.

        Returns:
            None. The API answers with no content.
        """
        self._transport.send("DELETE", f"companies/{segment(company, 'company')}")
