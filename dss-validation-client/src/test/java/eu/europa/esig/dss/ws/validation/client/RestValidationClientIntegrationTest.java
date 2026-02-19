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

import com.fasterxml.jackson.databind.ObjectMapper;
import eu.europa.esig.dss.model.FileDocument;
import eu.europa.esig.dss.ws.converter.RemoteDocumentConverter;
import eu.europa.esig.dss.ws.validation.dto.DataToValidateDTO;
import eu.europa.esig.dss.ws.validation.dto.WSReportsDTO;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Base64;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Integration test for {@link RestValidationClient} against the real dss-validation-server.
 * <p>
 * Requires dss-validation-server running on localhost:8080. Start it with:
 * {@code java -jar dss-validation-server/target/dss-validation-server-6.4.RC1.jar}
 * <p>
 * Uses signed PAdES/CAdES files from src/test/resources/validation/.
 */
@Tag("integration")
class RestValidationClientIntegrationTest {

	private static final String BASE_URL = "http://localhost:8080";
	private static RestValidationClient client;

	@BeforeAll
	static void assumeServerRunning() {
		try {
			URL url = new URL(BASE_URL + "/rest/validation/validateSignature");
			HttpURLConnection conn = (HttpURLConnection) url.openConnection();
			conn.setRequestMethod("POST");
			conn.setConnectTimeout(2000);
			conn.setReadTimeout(2000);
			conn.setRequestProperty("Content-Type", "application/json");
			conn.setDoOutput(true);
			try (OutputStream os = conn.getOutputStream()) {
				os.write("{}".getBytes());
			}
			int code = conn.getResponseCode();
			// 200 or 400 (Bad Request) means server is up
			Assumptions.assumeTrue(code == 200 || code == 400,
					"dss-validation-server not responding. Start with: java -jar dss-validation-server/target/dss-validation-server-6.4.RC1.jar");
		} catch (IOException e) {
			Assumptions.assumeTrue(false,
					"dss-validation-server not running on localhost:8080. Start with: java -jar dss-validation-server/target/dss-validation-server-6.4.RC1.jar");
		}
		client = new RestValidationClient(BASE_URL);
	}

	@Test
	void validateSignaturePAdES() throws URISyntaxException {
		File signedFile = getTestResource("validation/pades-bes.pdf");

		WSReportsDTO result = client.validateSignature(signedFile);

		assertNotNull(result);
		assertNotNull(result.getSimpleReport());
		assertNotNull(result.getDetailedReport());
		assertNotNull(result.getDiagnosticData());
	}

	@Test
	void validateSignatureWithValidationTime() throws URISyntaxException {
		File signedFile = getTestResource("validation/pades-bes.pdf");
		DataToValidateDTO request = new DataToValidateDTO();
		request.setSignedDocument(RemoteDocumentConverter.toRemoteDocument(new FileDocument(signedFile)));
		request.setValidationTime(new Date());

		WSReportsDTO result = client.validateSignature(request);

		assertNotNull(result);
		assertNotNull(result.getSimpleReport());
	}

	@Test
	void validateSignatureCAdES() throws URISyntaxException {
		File signedFile = getTestResource("validation/pkcs7.pdf");

		WSReportsDTO result = client.validateSignature(signedFile);

		assertNotNull(result);
		assertNotNull(result.getSimpleReport());
		assertNotNull(result.getDetailedReport());
	}

	/**
	 * Test API wrapper: JSON con file base64, reportType=simple, riceve reportPdf base64, salva in PDF.
	 */
	@Test
	@SuppressWarnings("unchecked")
	void validateWithWrapperApiSimple() throws Exception {
		File signedFile = getTestResource("validation/pades-bes.pdf");
		byte[] fileBytes = Files.readAllBytes(signedFile.toPath());
		String fileB64 = Base64.getEncoder().encodeToString(fileBytes);

		Map<String, String> request = new HashMap<>();
		request.put("file", fileB64);
		request.put("reportType", "simple");
		request.put("filename", "pades-bes.pdf");
		String jsonBody = new ObjectMapper().writeValueAsString(request);

		HttpURLConnection conn = (HttpURLConnection) new URL(BASE_URL + "/rest/validation/validateSignature").openConnection();
		conn.setRequestMethod("POST");
		conn.setConnectTimeout(5000);
		conn.setReadTimeout(10000);
		conn.setRequestProperty("Content-Type", "application/json");
		conn.setDoOutput(true);
		try (OutputStream os = conn.getOutputStream()) {
			os.write(jsonBody.getBytes(StandardCharsets.UTF_8));
		}

		int code = conn.getResponseCode();
		assertTrue(code == 200, "Expected 200, got " + code);

		String responseBody = new String(readAllBytes(conn.getInputStream()), StandardCharsets.UTF_8);
		Map<String, String> json = new ObjectMapper().readValue(responseBody, Map.class);

		String reportB64 = json.get("reportPdf");
		assertNotNull(reportB64);
		byte[] pdf = Base64.getDecoder().decode(reportB64);
		assertTrue(pdf.length > 0);
		assertTrue(new String(pdf, 0, Math.min(5, pdf.length)).startsWith("%PDF"));

		File outputFile = Files.createTempFile("integration-wrapper-simple-", ".pdf").toFile();
		outputFile.deleteOnExit();
		Files.write(outputFile.toPath(), pdf);
		assertTrue(outputFile.exists());
		assertTrue(outputFile.length() > 0);
	}

	/**
	 * Test API wrapper: reportType=advanced, validationDate UTC, salva report base64 in PDF.
	 */
	@Test
	@SuppressWarnings("unchecked")
	void validateWithWrapperApiAdvanced() throws Exception {
		File signedFile = getTestResource("validation/pades-bes.pdf");
		byte[] fileBytes = Files.readAllBytes(signedFile.toPath());
		String fileB64 = Base64.getEncoder().encodeToString(fileBytes);

		Map<String, String> request = new HashMap<>();
		request.put("file", fileB64);
		request.put("reportType", "advanced");
		request.put("validationDate", "2013-07-02T06:03:10Z");
		String jsonBody = new ObjectMapper().writeValueAsString(request);

		HttpURLConnection conn = (HttpURLConnection) new URL(BASE_URL + "/api/validate").openConnection();
		conn.setRequestMethod("POST");
		conn.setConnectTimeout(5000);
		conn.setReadTimeout(10000);
		conn.setRequestProperty("Content-Type", "application/json");
		conn.setDoOutput(true);
		try (OutputStream os = conn.getOutputStream()) {
			os.write(jsonBody.getBytes(StandardCharsets.UTF_8));
		}

		int code = conn.getResponseCode();
		assertTrue(code == 200, "Expected 200, got " + code);

		String responseBody = new String(readAllBytes(conn.getInputStream()), StandardCharsets.UTF_8);
		Map<String, String> json = new ObjectMapper().readValue(responseBody, Map.class);

		String reportB64 = json.get("reportPdf");
		assertNotNull(reportB64);
		byte[] pdf = Base64.getDecoder().decode(reportB64);
		assertTrue(pdf.length > 0);
		assertTrue(new String(pdf, 0, Math.min(5, pdf.length)).startsWith("%PDF"));

		File outputFile = Files.createTempFile("integration-wrapper-advanced-", ".pdf").toFile();
		outputFile.deleteOnExit();
		Files.write(outputFile.toPath(), pdf);
		assertTrue(outputFile.exists());
		assertTrue(outputFile.length() > 0);
	}

	private static byte[] readAllBytes(InputStream is) throws IOException {
		ByteArrayOutputStream buffer = new ByteArrayOutputStream();
		byte[] data = new byte[4096];
		int nRead;
		while ((nRead = is.read(data, 0, data.length)) != -1) {
			buffer.write(data, 0, nRead);
		}
		buffer.flush();
		return buffer.toByteArray();
	}

	private File getTestResource(String name) throws URISyntaxException {
		URL resource = getClass().getResource("/" + name);
		if (resource == null) {
			throw new IllegalStateException("Test resource not found: " + name);
		}
		return new File(resource.toURI());
	}
}
