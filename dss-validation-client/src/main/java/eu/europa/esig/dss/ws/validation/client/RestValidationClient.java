/**
 * DSS - Digital Signature Services
 * Copyright (C) 2015 European Commission, provided under the CEF programme
 * <p>
 * This file is part of the "DSS - Digital Signature Services" project.
 * <p>
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 * <p>
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 * <p>
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
 */
package eu.europa.esig.dss.ws.validation.client;

import eu.europa.esig.dss.model.DSSDocument;
import eu.europa.esig.dss.model.FileDocument;
import eu.europa.esig.dss.ws.converter.RemoteDocumentConverter;
import eu.europa.esig.dss.ws.dto.RemoteDocument;
import eu.europa.esig.dss.ws.validation.dto.DataToValidateDTO;
import eu.europa.esig.dss.ws.validation.dto.WSReportsDTO;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.json.MappingJackson2HttpMessageConverter;
import org.springframework.web.client.RestTemplate;

import java.io.File;
import java.util.Collections;
import java.util.List;

/**
 * HTTP client for the DSS Validation Server.
 * <p>
 * Reads PAdES/CAdES files, encapsulates them in DTOs, calls the validation APIs,
 * and returns the results (reports).
 */
public class RestValidationClient {

	private static final String DEFAULT_VALIDATE_SIGNATURE = "/rest/validation/validateSignature";
	private static final String DEFAULT_GET_ORIGINAL_DOCUMENTS = "/rest/validation/getOriginalDocuments";

	private final String baseUrl;
	private final RestTemplate restTemplate;

	/**
	 * Creates a client for the given base URL (e.g. http://localhost:8080).
	 *
	 * @param baseUrl base URL of the validation server (without trailing slash)
	 */
	public RestValidationClient(String baseUrl) {
		this(baseUrl, createDefaultRestTemplate());
	}

	private static RestTemplate createDefaultRestTemplate() {
		RestTemplate rest = new RestTemplate();
		rest.getMessageConverters().add(0, new MappingJackson2HttpMessageConverter());
		return rest;
	}

	/**
	 * Creates a client with a custom RestTemplate.
	 *
	 * @param baseUrl      base URL of the validation server (without trailing slash)
	 * @param restTemplate custom RestTemplate (e.g. with timeout, auth)
	 */
	public RestValidationClient(String baseUrl, RestTemplate restTemplate) {
		this.baseUrl = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
		this.restTemplate = restTemplate;
	}

	/**
	 * Validates the signed document and returns the full reports.
	 *
	 * @param signedDocument PAdES/CAdES file to validate
	 * @return validation reports (DiagnosticData, SimpleReport, DetailedReport)
	 */
	public WSReportsDTO validateSignature(File signedDocument) {
		return validateSignature(new FileDocument(signedDocument));
	}

	/**
	 * Validates the signed document and returns the full reports.
	 *
	 * @param signedDocument PAdES/CAdES document to validate
	 * @return validation reports (DiagnosticData, SimpleReport, DetailedReport)
	 */
	public WSReportsDTO validateSignature(DSSDocument signedDocument) {
		return validateSignature(buildRequest(signedDocument));
	}

	/**
	 * Validates using a full request DTO (e.g. with validationTime, policy, originalDocuments).
	 *
	 * @param dataToValidate request DTO
	 * @return validation reports
	 */
	public WSReportsDTO validateSignature(DataToValidateDTO dataToValidate) {
		return restTemplate.postForObject(baseUrl + DEFAULT_VALIDATE_SIGNATURE, dataToValidate, WSReportsDTO.class);
	}

	/**
	 * Returns the original documents for a detached signature.
	 *
	 * @param signedDocument signed file (e.g. .p7s)
	 * @param originalDocument detached content
	 * @return list of original documents
	 */
	public List<RemoteDocument> getOriginalDocuments(File signedDocument, File originalDocument) {
		DataToValidateDTO request = new DataToValidateDTO();
		request.setSignedDocument(RemoteDocumentConverter.toRemoteDocument(new FileDocument(signedDocument)));
		request.setOriginalDocuments(Collections.singletonList(RemoteDocumentConverter.toRemoteDocument(new FileDocument(originalDocument))));
		return getOriginalDocuments(request);
	}

	/**
	 * Returns the original documents for the given request.
	 *
	 * @param dataToValidate request DTO
	 * @return list of original documents
	 */
	public List<RemoteDocument> getOriginalDocuments(DataToValidateDTO dataToValidate) {
		ParameterizedTypeReference<List<RemoteDocument>> typeRef = new ParameterizedTypeReference<List<RemoteDocument>>() {};
		ResponseEntity<List<RemoteDocument>> response = restTemplate.exchange(
				baseUrl + DEFAULT_GET_ORIGINAL_DOCUMENTS,
				HttpMethod.POST,
				new HttpEntity<>(dataToValidate),
				typeRef);
		return response.getBody();
	}

	private DataToValidateDTO buildRequest(DSSDocument signedDocument) {
		DataToValidateDTO request = new DataToValidateDTO();
		request.setSignedDocument(RemoteDocumentConverter.toRemoteDocument(signedDocument));
		return request;
	}
}
