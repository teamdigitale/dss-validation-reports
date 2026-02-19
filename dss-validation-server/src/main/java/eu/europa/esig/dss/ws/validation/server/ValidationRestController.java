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
package eu.europa.esig.dss.ws.validation.server;

import eu.europa.esig.dss.ws.dto.RemoteDocument;
import eu.europa.esig.dss.ws.validation.dto.DataToValidateDTO;
import eu.europa.esig.dss.ws.validation.dto.WSReportsDTO;
import eu.europa.esig.dss.ws.validation.rest.RestDocumentValidationServiceImpl;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * REST controller for document validation and report generation.
 * <p>
 * Exposes:
 * <ul>
 *   <li>POST /rest/validation/validateSignature - returns validation reports (JSON, SimpleReport + DetailedReport XML)</li>
 *   <li>POST /rest/validation/getOriginalDocuments - returns original documents</li>
 * </ul>
 * <p>
 * PDF reports are available via POST /api/validate (JSON with base64 request/response).
 */
@RestController
@RequestMapping("/rest/validation")
public class ValidationRestController {

	private final RestDocumentValidationServiceImpl validationService;

	public ValidationRestController(RestDocumentValidationServiceImpl validationService) {
		this.validationService = validationService;
	}

	/**
	 * Validates the signed document and returns the full reports (DiagnosticData, SimpleReport, DetailedReport, ETSI Validation Report).
	 */
	@PostMapping(value = "/validateSignature", produces = MediaType.APPLICATION_JSON_VALUE, consumes = MediaType.APPLICATION_JSON_VALUE)
	public WSReportsDTO validateSignature(@RequestBody DataToValidateDTO dataToValidate) {
		return validationService.validateSignature(dataToValidate);
	}

	/**
	 * Returns the original documents for a detached signature.
	 */
	@PostMapping(value = "/getOriginalDocuments", produces = MediaType.APPLICATION_JSON_VALUE, consumes = MediaType.APPLICATION_JSON_VALUE)
	public List<RemoteDocument> getOriginalDocuments(@RequestBody DataToValidateDTO dataToValidate) {
		return validationService.getOriginalDocuments(dataToValidate);
	}
}
