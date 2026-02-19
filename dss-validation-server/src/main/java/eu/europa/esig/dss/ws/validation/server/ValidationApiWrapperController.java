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
import eu.europa.esig.dss.ws.dto.exception.DSSRemoteServiceException;
import eu.europa.esig.dss.ws.validation.dto.DataToValidateDTO;
import eu.europa.esig.dss.ws.validation.dto.WSReportsDTO;
import eu.europa.esig.dss.ws.validation.rest.RestDocumentValidationServiceImpl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.time.format.DateTimeParseException;
import java.util.Base64;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;

/**
 * API wrapper for the Python client: accepts base64 JSON, validates, returns report PDF in base64.
 */
@RestController
@RequestMapping("/api")
public class ValidationApiWrapperController {

	private static final String REPORT_TYPE_SIMPLE = "simple";
	private static final String REPORT_TYPE_ADVANCED = "advanced";

	private final RestDocumentValidationServiceImpl validationService;
	private final ReportPdfService reportPdfService;

	public ValidationApiWrapperController(RestDocumentValidationServiceImpl validationService,
			ReportPdfService reportPdfService) {
		this.validationService = validationService;
		this.reportPdfService = reportPdfService;
	}

	/**
	 * Validates the signed document and returns the requested report PDF.
	 * <p>
	 * Request: JSON with:
	 * <ul>
	 *   <li>file (required): base64-encoded document bytes (PAdES, CAdES, XAdES, JAdES, ASiC)</li>
	 *   <li>validationDate (optional): UTC date/time in ISO 8601, e.g. "2013-07-02T06:03:10Z"</li>
	 *   <li>reportType (optional): "simple" or "advanced" (default: "simple")</li>
	 * </ul>
	 * Response: JSON with base64-encoded PDF:
	 * <pre>
	 * {
	 *   "reportPdf": "&lt;base64&gt;"
	 * }
	 * </pre>
	 */
	@PostMapping(value = "/validate", produces = MediaType.APPLICATION_JSON_VALUE, consumes = MediaType.APPLICATION_JSON_VALUE)
	public ResponseEntity<Map<String, String>> validate(@RequestBody Map<String, Object> request) {

		Object fileObj = request.get("file");
		if (fileObj == null || !(fileObj instanceof String)) {
			throw new DSSRemoteServiceException("Field 'file' (base64) is required");
		}

		try {
			byte[] bytes = Base64.getDecoder().decode((String) fileObj);
			if (bytes == null || bytes.length == 0) {
				throw new DSSRemoteServiceException("File content is empty");
			}

			String filename = request.containsKey("filename") && request.get("filename") instanceof String
					? (String) request.get("filename") : "signed-document";

			RemoteDocument signedDocument = new RemoteDocument(bytes, filename);
			DataToValidateDTO dataToValidate = new DataToValidateDTO();
			dataToValidate.setSignedDocument(signedDocument);

			Object validationDateObj = request.get("validationDate");
			if (validationDateObj != null && validationDateObj instanceof String) {
				String validationDateStr = ((String) validationDateObj).trim();
				if (!validationDateStr.isEmpty()) {
					dataToValidate.setValidationTime(parseValidationDate(validationDateStr));
				}
			}

			String reportType = request.containsKey("reportType") && request.get("reportType") instanceof String
					? ((String) request.get("reportType")).trim().toLowerCase() : REPORT_TYPE_SIMPLE;

			WSReportsDTO reports = validationService.validateSignature(dataToValidate);

			byte[] pdf;
			if (REPORT_TYPE_ADVANCED.equals(reportType)) {
				pdf = reportPdfService.generateDetailedReportPdf(reports.getDetailedReport());
			} else if (REPORT_TYPE_SIMPLE.equals(reportType)) {
				pdf = reportPdfService.generateSimpleReportPdf(reports.getSimpleReport());
			} else {
				throw new DSSRemoteServiceException("reportType must be 'simple' or 'advanced', got: " + reportType);
			}

			Map<String, String> result = new HashMap<>();
			result.put("reportPdf", Base64.getEncoder().encodeToString(pdf));

			return ResponseEntity.ok(result);
		} catch (DSSRemoteServiceException e) {
			throw e;
		} catch (Exception e) {
			throw new DSSRemoteServiceException("Validation failed: " + e.getMessage(), e);
		}
	}

	private Date parseValidationDate(String str) {
		try {
			Instant instant = Instant.parse(str);
			return Date.from(instant);
		} catch (DateTimeParseException e) {
			throw new DSSRemoteServiceException(
					"Invalid validationDate format. Use ISO 8601 UTC, e.g. 2013-07-02T06:03:10Z");
		}
	}
}
