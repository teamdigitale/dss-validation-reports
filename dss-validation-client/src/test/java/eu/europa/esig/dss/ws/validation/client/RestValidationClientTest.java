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

import eu.europa.esig.dss.model.FileDocument;
import eu.europa.esig.dss.ws.converter.RemoteDocumentConverter;
import eu.europa.esig.dss.ws.dto.RemoteDocument;
import eu.europa.esig.dss.ws.validation.dto.DataToValidateDTO;
import eu.europa.esig.dss.ws.validation.dto.WSReportsDTO;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestTemplate;

import java.io.File;
import java.net.URISyntaxException;
import java.util.Date;

import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/**
 * Test for {@link RestValidationClient}.
 */
class RestValidationClientTest {

	private static final String BASE_URL = "http://localhost:8080";
	private RestValidationClient client;
	private MockRestServiceServer mockServer;
	private RestTemplate restTemplate;

	@BeforeEach
	void setUp() {
		restTemplate = new RestTemplate();
		restTemplate.getMessageConverters().add(0, new org.springframework.http.converter.json.MappingJackson2HttpMessageConverter());
		mockServer = MockRestServiceServer.createServer(restTemplate);
		client = new RestValidationClient(BASE_URL, restTemplate);
	}

	@Test
	void validateSignature() throws Exception {
		File signedFile = getTestResource("sample-signed.pdf");

		String responseJson = "{\"simpleReport\":{},\"detailedReport\":{},\"diagnosticData\":{}}";
		mockServer.expect(requestTo(BASE_URL + "/rest/validation/validateSignature"))
				.andRespond(withSuccess(responseJson, MediaType.APPLICATION_JSON));

		WSReportsDTO result = client.validateSignature(signedFile);

		mockServer.verify();
		assertNotNull(result);
	}

	@Test
	void validateSignatureWithDataToValidateDTO() throws Exception {
		File signedFile = getTestResource("sample-signed.pdf");
		DataToValidateDTO request = new DataToValidateDTO();
		request.setSignedDocument(RemoteDocumentConverter.toRemoteDocument(new FileDocument(signedFile)));
		request.setValidationTime(new Date());

		String responseJson = "{\"simpleReport\":{},\"detailedReport\":{},\"diagnosticData\":{}}";
		mockServer.expect(requestTo(BASE_URL + "/rest/validation/validateSignature"))
				.andRespond(withSuccess(responseJson, MediaType.APPLICATION_JSON));

		WSReportsDTO result = client.validateSignature(request);

		mockServer.verify();
		assertNotNull(result);
	}

	private File getTestResource(String name) throws URISyntaxException {
		return new File(getClass().getResource("/" + name).toURI());
	}
}
